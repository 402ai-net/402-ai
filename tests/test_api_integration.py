from __future__ import annotations

import hashlib
from types import SimpleNamespace

import pytest
from fastapi.responses import JSONResponse
from lib.sideshift import SideShiftError


def test_metrics_endpoint_available(client):
    resp = client.get("/api/v1/metrics")
    assert resp.status_code == 200
    assert "requests_total" in resp.text


def test_catalog_endpoint_available(client):
    resp = client.get("/api/v1/catalog")
    assert resp.status_code == 200
    body = resp.json()
    assert "apis" in body
    assert "openai" in body["apis"]


def test_llms_txt_route(client):
    resp = client.get("/llms.txt")
    assert resp.status_code == 200
    assert "402ai.net" in resp.text


def test_health_route_with_mocked_phoenix(client, app_module, monkeypatch):
    async def _balance():
        return {"balanceSat": 12345}

    monkeypatch.setattr(app_module.phoenix_client, "get_balance", _balance)
    resp = client.get("/api/v1/health")
    assert resp.status_code == 200
    assert resp.json()["phoenix"]["ok"] is True


def test_proxy_returns_402_invoice_without_auth(client, app_module, monkeypatch):
    monkeypatch.setattr(app_module.topup_store, "ready", True)

    async def _create_account():
        return "acct_new", "abl_new_token"

    async def _create_invoice(amount_sats: int, description: str):
        return {"paymentHash": "a" * 64, "serialized": "lnbc1invoice"}

    monkeypatch.setattr(app_module.topup_store, "create_account", _create_account)
    monkeypatch.setattr(app_module.phoenix_client, "create_invoice", _create_invoice)
    resp = client.post(
        "/api/v1/openai/v1/chat/completions",
        json={"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "hello"}]},
    )
    assert resp.status_code == 402
    body = resp.json()
    assert body["payment_hash"] == "a" * 64
    assert body["token"] == "abl_new_token"


def test_token_path_debits_and_proxies(client, app_module, monkeypatch):
    calls: dict[str, int] = {"debit": 0}
    monkeypatch.setattr(app_module.topup_store, "ready", True)

    async def _get_account_id_by_token(token: str):
        return "acct_token"

    async def _debit(
        token: str,
        amount_sats: int,
        endpoint: str,
        amount_usd_micros: int = 0,
    ):
        calls["debit"] += 1
        return 100

    async def _proxy_with_usage(*args, **kwargs):  # noqa: ANN002, ANN003
        return JSONResponse({"ok": True}, status_code=200), {"prompt_tokens": 1, "completion_tokens": 1}

    async def _credit_account_balance(account_id: str, amount_sats: int, reason: str, amount_usd_micros: int = 0):
        return 100

    async def _debit_account_balance(
        account_id: str,
        amount_sats: int,
        endpoint: str,
        amount_usd_micros: int = 0,
        allow_debt: bool = False,
    ):
        return 100

    monkeypatch.setattr(app_module.topup_store, "get_account_id_by_token", _get_account_id_by_token)
    monkeypatch.setattr(app_module.topup_store, "debit_token_balance", _debit)
    monkeypatch.setattr(app_module.topup_store, "credit_account_balance", _credit_account_balance)
    monkeypatch.setattr(app_module.topup_store, "debit_account_balance", _debit_account_balance)
    monkeypatch.setattr(app_module, "_proxy_upstream_with_usage", _proxy_with_usage)

    resp = client.post(
        "/api/v1/openai/v1/chat/completions",
        headers={"X-Token": "abl_test_token"},
        json={"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "hello"}]},
    )
    assert resp.status_code == 200
    assert resp.json()["ok"] is True
    assert calls["debit"] == 1


def test_token_insufficient_balance_falls_back_to_l402(client, app_module, monkeypatch):
    monkeypatch.setattr(app_module.topup_store, "ready", True)

    async def _get_account_id_by_token(token: str):
        return "acct_existing"

    async def _debit(token: str, amount_sats: int, endpoint: str, amount_usd_micros: int = 0):
        raise app_module.TopupInsufficientBalance(balance_sats=5, required_sats=50)

    async def _create_invoice(amount_sats: int, description: str):
        return {"paymentHash": "b" * 64, "serialized": "lnbc1fallback"}

    monkeypatch.setattr(app_module.topup_store, "get_account_id_by_token", _get_account_id_by_token)
    monkeypatch.setattr(app_module.topup_store, "debit_token_balance", _debit)
    monkeypatch.setattr(app_module.phoenix_client, "create_invoice", _create_invoice)

    resp = client.post(
        "/api/v1/openai/v1/chat/completions",
        headers={"X-Token": "abl_test_token"},
        json={"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "hello"}]},
    )
    assert resp.status_code == 402
    body = resp.json()
    assert body["payment_hash"] == "b" * 64


def test_variable_l402_path_succeeds(client, app_module, monkeypatch):
    preimage = "22" * 32
    payment_hash = hashlib.sha256(bytes.fromhex(preimage)).hexdigest()
    macaroon = app_module._create_l402_macaroon(payment_hash, 100, account_id="acct_l402")

    async def _proxy_with_usage(*args, **kwargs):  # noqa: ANN002, ANN003
        return JSONResponse({"ok": True}, status_code=200), {"input_tokens": 1, "output_tokens": 1}

    async def _credit_account_balance(account_id: str, amount_sats: int, reason: str, amount_usd_micros: int = 0):
        return 0

    async def _debit_account_balance(
        account_id: str,
        amount_sats: int,
        endpoint: str,
        amount_usd_micros: int = 0,
        allow_debt: bool = False,
    ):
        return 0

    monkeypatch.setattr(app_module.topup_store, "ready", True)
    monkeypatch.setattr(app_module, "_proxy_upstream_with_usage", _proxy_with_usage)
    monkeypatch.setattr(app_module.topup_store, "credit_account_balance", _credit_account_balance)
    monkeypatch.setattr(app_module.topup_store, "debit_account_balance", _debit_account_balance)

    resp = client.post(
        "/api/v1/openai/v1/chat/completions",
        headers={"Authorization": f"L402 {macaroon}:{preimage}"},
        json={"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "hello"}]},
    )
    assert resp.status_code == 200
    assert resp.json()["ok"] is True


def test_flat_endpoint_invalid_model_fails_before_payment(client, app_module, monkeypatch):
    async def _create_invoice(amount_sats: int, description: str):  # pragma: no cover
        raise AssertionError("create_invoice should not be called for invalid models")

    monkeypatch.setattr(app_module.phoenix_client, "create_invoice", _create_invoice)
    resp = client.post(
        "/api/v1/openai/v1/moderations",
        json={"model": "not-a-real-model", "input": "hello"},
    )
    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "model_not_supported"


def test_topup_coins_unavailable_when_sideshift_not_set(client, app_module, monkeypatch):
    monkeypatch.setattr(app_module, "sideshift_client", None)
    resp = client.get("/api/v1/topup/coins")
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "swap_unavailable"


def test_create_topup_accepts_amount_usd(client, app_module, monkeypatch):
    monkeypatch.setattr(app_module.topup_store, "ready", True)
    calls: dict[str, int] = {}

    async def _create_invoice(amount_sats: int, description: str):
        calls["amount_sats"] = amount_sats
        return {"paymentHash": "c" * 64, "serialized": "lnbc1topupinvoice"}

    async def _create_topup_invoice(  # noqa: ANN001
        payment_hash: str,
        amount_sats: int,
        account_id,
        amount_usd_micros: int = 0,
    ):
        calls["stored_sats"] = amount_sats
        calls["stored_usd_micros"] = amount_usd_micros
        return None

    monkeypatch.setattr(app_module.phoenix_client, "create_invoice", _create_invoice)
    monkeypatch.setattr(app_module.topup_store, "create_topup_invoice", _create_topup_invoice)

    resp = client.post("/api/v1/topup", json={"amount_usd": 1.25})
    assert resp.status_code == 402
    body = resp.json()
    assert body["amount_sats"] == 1250
    assert body["amount_usd"] == 1.25
    assert body["amount_usd_micros"] == 1_250_000
    assert calls["amount_sats"] == 1250
    assert calls["stored_sats"] == 1250
    assert calls["stored_usd_micros"] == 1_250_000


def test_create_topup_rejects_amount_sats_only(client, app_module, monkeypatch):
    monkeypatch.setattr(app_module.topup_store, "ready", True)
    resp = client.post("/api/v1/topup", json={"amount_sats": 120})
    assert resp.status_code == 400
    body = resp.json()
    assert body["error"]["code"] == "invalid_amount"
    assert "amount_usd is required" in body["error"]["message"]


def test_create_swap_topup_mocked_flow(client, app_module, monkeypatch):
    monkeypatch.setattr(app_module.topup_store, "ready", True)
    monkeypatch.setattr(app_module, "SUPPORTED_COINS", [{"coin": "BTC", "network": "bitcoin", "name": "Bitcoin"}])
    calls: dict[str, int] = {}

    async def _create_invoice(amount_sats: int, description: str):
        calls["amount_sats"] = amount_sats
        return {"paymentHash": "b" * 64, "serialized": "lnbc1swapinvoice"}

    async def _create_topup_invoice(  # noqa: ANN001
        payment_hash: str,
        amount_sats: int,
        account_id,
        amount_usd_micros: int = 0,
    ):
        calls["stored_sats"] = amount_sats
        calls["stored_usd_micros"] = amount_usd_micros
        return None

    async def _create_swap_topup(**kwargs):  # noqa: ANN003
        return None

    monkeypatch.setattr(app_module.phoenix_client, "create_invoice", _create_invoice)
    monkeypatch.setattr(app_module.topup_store, "create_topup_invoice", _create_topup_invoice)
    monkeypatch.setattr(app_module.topup_store, "create_swap_topup", _create_swap_topup)

    class _SideShift:
        async def create_fixed_shift(self, **kwargs):  # noqa: ANN003
            return {
                "id": "shift_123",
                "depositAddress": "bc1qtestaddress",
                "depositAmount": "0.0001",
                "expiresAt": "2026-03-04T00:00:00Z",
            }

    monkeypatch.setattr(app_module, "sideshift_client", _SideShift())
    resp = client.post(
        "/api/v1/topup/swap",
        headers={"cf-connecting-ip": "8.8.8.8"},
        json={"amount_usd": 1.2, "deposit_coin": "BTC", "deposit_network": "bitcoin"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["shift_id"] == "shift_123"
    assert body["payment_hash"] == "b" * 64
    assert body["amount_sats"] == 1200
    assert body["amount_usd"] == 1.2
    assert body["amount_usd_micros"] == 1_200_000
    assert calls["amount_sats"] == 1200
    assert calls["stored_sats"] == 1200
    assert calls["stored_usd_micros"] == 1_200_000


def test_create_swap_topup_requires_public_user_ip(client, app_module, monkeypatch):
    monkeypatch.setattr(app_module.topup_store, "ready", True)
    monkeypatch.setattr(app_module, "SUPPORTED_COINS", [{"coin": "BTC", "network": "bitcoin", "name": "Bitcoin"}])

    async def _create_invoice(amount_sats: int, description: str):  # pragma: no cover
        raise AssertionError("create_invoice should not be called when user IP is missing")

    monkeypatch.setattr(app_module.phoenix_client, "create_invoice", _create_invoice)

    class _SideShift:
        async def create_fixed_shift(self, **kwargs):  # noqa: ANN003
            raise AssertionError("create_fixed_shift should not be called when user IP is missing")

    monkeypatch.setattr(app_module, "sideshift_client", _SideShift())
    resp = client.post(
        "/api/v1/topup/swap",
        json={"amount_usd": 1.2, "deposit_coin": "BTC", "deposit_network": "bitcoin"},
    )
    assert resp.status_code == 400
    body = resp.json()
    assert body["error"]["code"] == "missing_user_ip"


def test_create_swap_topup_maps_access_denied_to_503(client, app_module, monkeypatch):
    monkeypatch.setattr(app_module.topup_store, "ready", True)
    monkeypatch.setattr(app_module, "SUPPORTED_COINS", [{"coin": "BTC", "network": "bitcoin", "name": "Bitcoin"}])

    async def _create_invoice(amount_sats: int, description: str):
        return {"paymentHash": "d" * 64, "serialized": "lnbc1swapinvoice"}

    async def _create_topup_invoice(  # noqa: ANN001
        payment_hash: str,
        amount_sats: int,
        account_id,
        amount_usd_micros: int = 0,
    ):
        return None

    monkeypatch.setattr(app_module.phoenix_client, "create_invoice", _create_invoice)
    monkeypatch.setattr(app_module.topup_store, "create_topup_invoice", _create_topup_invoice)

    class _SideShift:
        async def create_fixed_shift(self, **kwargs):  # noqa: ANN003
            raise SideShiftError(
                "sideshift returned 403: Access denied",
                status_code=403,
                provider_code="ACCESS_DENIED",
                provider_message="Access denied",
            )

    monkeypatch.setattr(app_module, "sideshift_client", _SideShift())
    resp = client.post(
        "/api/v1/topup/swap",
        headers={"cf-connecting-ip": "8.8.4.4"},
        json={"amount_usd": 1.2, "deposit_coin": "BTC", "deposit_network": "bitcoin"},
    )
    assert resp.status_code == 503
    body = resp.json()
    assert body["error"]["code"] == "swap_provider_denied"


def test_create_swap_topup_rejects_amount_sats_only(client, app_module, monkeypatch):
    monkeypatch.setattr(app_module.topup_store, "ready", True)
    monkeypatch.setattr(app_module, "SUPPORTED_COINS", [{"coin": "BTC", "network": "bitcoin", "name": "Bitcoin"}])

    class _SideShift:
        async def create_fixed_shift(self, **kwargs):  # noqa: ANN003
            return {}

    monkeypatch.setattr(app_module, "sideshift_client", _SideShift())
    resp = client.post(
        "/api/v1/topup/swap",
        json={"amount_sats": 120, "deposit_coin": "BTC", "deposit_network": "bitcoin"},
    )
    assert resp.status_code == 400
    body = resp.json()
    assert body["error"]["code"] == "invalid_amount"
    assert "amount_usd is required" in body["error"]["message"]


def test_swap_status_paid_auto_claim(client, app_module, monkeypatch):
    preimage = "11" * 32
    payment_hash = hashlib.sha256(bytes.fromhex(preimage)).hexdigest()
    monkeypatch.setattr(app_module.topup_store, "ready", True)

    class _SideShift:
        async def get_shift(self, shift_id: str):
            return {
                "id": shift_id,
                "status": "settled",
                "depositAddress": "bc1qx",
                "depositAmount": "0.01",
            }

    async def _update_status(shift_id: str, status: str):
        return None

    async def _get_swap_topup(shift_id: str):
        return {"payment_hash": payment_hash}

    async def _incoming(payment_hash_: str):
        return {"isPaid": True, "preimage": preimage}

    async def _claim(payment_hash: str, token):  # noqa: ANN001
        return SimpleNamespace(token="abl_claimed", balance_sats=321)

    monkeypatch.setattr(app_module, "sideshift_client", _SideShift())
    monkeypatch.setattr(app_module.topup_store, "update_swap_topup_status", _update_status)
    monkeypatch.setattr(app_module.topup_store, "get_swap_topup", _get_swap_topup)
    monkeypatch.setattr(app_module.topup_store, "claim_topup_invoice", _claim)
    monkeypatch.setattr(app_module.phoenix_client, "get_incoming_payment", _incoming)

    resp = client.get("/api/v1/topup/swap/status/shift_321")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "paid"
    assert body["token"] == "abl_claimed"
    assert body["balance_sats"] == 321


@pytest.mark.asyncio
async def test_settle_usage_refunds_difference(app_module, monkeypatch):
    calls: dict[str, int] = {"credited_sats": 0, "credited_usd_micros": 0}

    async def _actual_usd(price_type: str, model: str, usage: dict):
        return 0.03

    async def _usd_to_sats(usd: float):
        return 20

    async def _credit(
        account_id: str,
        diff: int,
        endpoint: str,
        amount_usd_micros: int = 0,
    ):
        calls["credited_sats"] += diff
        calls["credited_usd_micros"] += amount_usd_micros
        return 100

    async def _debit(
        account_id: str,
        amount_sats: int,
        endpoint: str,
        amount_usd_micros: int = 0,
        allow_debt: bool = False,
    ):
        return 0

    monkeypatch.setattr(app_module.pricing_engine, "actual_cost_usd", _actual_usd)
    monkeypatch.setattr(app_module.pricing_engine, "usd_to_sats", _usd_to_sats)
    monkeypatch.setattr(app_module.topup_store, "ready", True)
    monkeypatch.setattr(app_module.topup_store, "credit_account_balance", _credit)
    monkeypatch.setattr(app_module.topup_store, "debit_account_balance", _debit)

    await app_module._settle_usage(
        account_id="acct_123",
        estimated_sats=50,
        estimated_usd_micros=50_000,
        usage_data={"prompt_tokens": 1, "completion_tokens": 1},
        model="gpt-4o-mini",
        price_type="token_usage",
        endpoint_str="openai:/v1/chat/completions",
    )
    assert calls["credited_sats"] == 20
    assert calls["credited_usd_micros"] == 20_000


def test_unified_models_endpoint(client):
    resp = client.get("/api/v1/models")
    assert resp.status_code == 200
    body = resp.json()
    assert body["object"] == "list"
    assert any(model["id"] == "gpt-4o-mini" for model in body["data"])


def test_catalog_exposes_pricing_types(client):
    resp = client.get("/api/v1/catalog")
    assert resp.status_code == 200
    endpoints = resp.json()["apis"]["openai"]["endpoints"]
    by_path = {item["path"]: item for item in endpoints}
    assert by_path["/v1/chat/completions"]["pricing"] == "token_usage"
    assert by_path["/v1/audio/transcriptions"]["settlement_mode"] == "variable"
    assert "usd_per_mchar" in by_path["/v1/audio/speech"]["models"]["tts-1"]


def test_unified_chat_routes_and_sets_headers(client, app_module, monkeypatch):
    async def _create_payment_required(api_name: str, endpoint_path: str, request):  # noqa: ANN001
        return JSONResponse(
            {
                "provider": api_name,
                "model": getattr(request.state, "routed_model", None),
                "path": endpoint_path,
            },
            status_code=200,
        )

    monkeypatch.setattr(app_module, "create_payment_required", _create_payment_required)
    resp = client.post(
        "/api/v1/chat/completions",
        json={"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "hello"}]},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["provider"] == "openai"
    assert body["model"] == "gpt-4o-mini"
    assert body["path"] == "v1/chat/completions"
    assert resp.headers["X-Routed-Provider"] == "openai"
    assert resp.headers["X-Routed-Model"] == "gpt-4o-mini"
    assert resp.headers["X-Routed-Mode"] == "single-api-v1"


def test_unified_model_not_supported(client):
    resp = client.post(
        "/api/v1/chat/completions",
        json={"model": "not-a-real-model", "messages": [{"role": "user", "content": "hello"}]},
    )
    assert resp.status_code == 400
    body = resp.json()
    assert body["error"]["code"] == "model_not_supported"
