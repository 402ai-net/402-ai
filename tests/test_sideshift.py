from __future__ import annotations

import pytest

import lib.sideshift as sideshift
from lib.sideshift import SideShiftClient, SideShiftError


@pytest.mark.asyncio
async def test_create_fixed_shift_uses_quote_then_shift(monkeypatch: pytest.MonkeyPatch):
    calls = []

    async def fake_request(self, method: str, path: str, json_body=None, user_ip=None):
        calls.append((method, path, json_body, user_ip))
        if path == "/quotes":
            return {"id": "quote_123"}
        if path == "/shifts/fixed":
            return {"id": "shift_123", "depositAddress": "abc"}
        return {}

    monkeypatch.setattr(SideShiftClient, "_request", fake_request)
    client = SideShiftClient("affiliate_1", "secret_1")

    result = await client.create_fixed_shift(
        deposit_coin="LTC",
        deposit_network="litecoin",
        settle_address="lnbc1...",
        settle_amount_btc="0.00001000",
        refund_address="ltc1refund",
        user_ip="203.0.113.10",
    )

    assert result["id"] == "shift_123"
    assert len(calls) == 2

    quote_call = calls[0]
    assert quote_call[0] == "POST"
    assert quote_call[1] == "/quotes"
    assert quote_call[2]["depositCoin"] == "LTC"
    assert quote_call[2]["depositNetwork"] == "litecoin"
    assert quote_call[2]["settleAmount"] == "0.00001000"
    assert quote_call[3] == "203.0.113.10"

    shift_call = calls[1]
    assert shift_call[0] == "POST"
    assert shift_call[1] == "/shifts/fixed"
    assert shift_call[2]["quoteId"] == "quote_123"
    assert shift_call[2]["settleAddress"] == "lnbc1..."
    assert shift_call[2]["affiliateId"] == "affiliate_1"
    assert shift_call[2]["refundAddress"] == "ltc1refund"
    assert "settleAmount" not in shift_call[2]


@pytest.mark.asyncio
async def test_create_fixed_shift_errors_when_quote_has_no_id(monkeypatch: pytest.MonkeyPatch):
    async def fake_request(self, method: str, path: str, json_body=None, user_ip=None):
        if path == "/quotes":
            return {}
        return {"id": "shift_123"}

    monkeypatch.setattr(SideShiftClient, "_request", fake_request)
    client = SideShiftClient("affiliate_1", "secret_1")

    with pytest.raises(SideShiftError, match="quote response missing id"):
        await client.create_fixed_shift(
            deposit_coin="LTC",
            deposit_network="litecoin",
            settle_address="lnbc1...",
            settle_amount_btc="0.00001000",
        )


@pytest.mark.asyncio
async def test_request_adds_user_ip_header(monkeypatch: pytest.MonkeyPatch):
    captured = {}

    class FakeResponse:
        status_code = 200

        def json(self):
            return {"ok": True}

    class FakeAsyncClient:
        def __init__(self, timeout: int):
            self.timeout = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def request(self, method, url, headers=None, json=None):
            captured["method"] = method
            captured["url"] = url
            captured["headers"] = headers
            captured["json"] = json
            return FakeResponse()

    monkeypatch.setattr(sideshift.httpx, "AsyncClient", FakeAsyncClient)

    client = SideShiftClient("affiliate_1", "secret_1")
    result = await client._request(
        "POST",
        "/quotes",
        json_body={"foo": "bar"},
        user_ip="203.0.113.10",
    )

    assert result == {"ok": True}
    assert captured["method"] == "POST"
    assert captured["url"].endswith("/quotes")
    assert captured["headers"]["x-sideshift-secret"] == "secret_1"
    assert captured["headers"]["x-user-ip"] == "203.0.113.10"
    assert captured["json"] == {"foo": "bar"}


@pytest.mark.asyncio
async def test_request_raises_rich_error_on_http_failure(monkeypatch: pytest.MonkeyPatch):
    class FakeResponse:
        status_code = 403
        text = '{"error":{"message":"Access denied","code":"ACCESS_DENIED"}}'

        def json(self):
            return {"error": {"message": "Access denied", "code": "ACCESS_DENIED"}}

    class FakeAsyncClient:
        def __init__(self, timeout: int):
            self.timeout = timeout

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def request(self, method, url, headers=None, json=None):
            return FakeResponse()

    monkeypatch.setattr(sideshift.httpx, "AsyncClient", FakeAsyncClient)

    client = SideShiftClient("affiliate_1", "secret_1")
    with pytest.raises(SideShiftError) as exc_info:
        await client._request(
            "POST",
            "/quotes",
            json_body={"foo": "bar"},
            user_ip="203.0.113.10",
        )

    exc = exc_info.value
    assert exc.status_code == 403
    assert exc.provider_code == "ACCESS_DENIED"
    assert exc.provider_message == "Access denied"
