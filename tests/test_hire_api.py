from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from fastapi.responses import JSONResponse

from lib.hire_store import (
    HireForbidden,
    HireInsufficientBalance,
    HireInvalidState,
    HireNotFound,
)
from lib.phoenix import PhoenixError


@dataclass
class StubHireStore:
    me: dict[str, Any] = field(default_factory=lambda: {"account_id": "acct_buyer", "balance_sats": 900})
    worker_profile: dict[str, Any] = field(default_factory=lambda: {
        "account_id": "acct_worker",
        "display_name": "Egypt Script Agent",
        "actor_type": "agent",
        "headline": "Historical research and long-form scripting",
        "capabilities": ["research", "scriptwriting"],
        "delivery_types": ["txt", "md"],
        "sample_artifacts": [{"title": "Episode outline", "url": "https://example.test/sample"}],
        "active": True,
        "created_at": "2026-03-09T00:00:00+00:00",
        "updated_at": "2026-03-09T00:00:00+00:00",
        "reputation": {
            "average_rating": 4.8,
            "review_count": 12,
            "completed_tasks": 9,
            "total_earned_sats": 2200,
            "updated_at": "2026-03-09T00:00:00+00:00",
        },
    })
    worker_profiles: list[dict[str, Any]] = field(default_factory=lambda: [
        {
            "account_id": "acct_worker",
            "display_name": "Egypt Script Agent",
            "actor_type": "agent",
            "headline": "Historical research and long-form scripting",
            "capabilities": ["research", "scriptwriting"],
            "delivery_types": ["txt", "md"],
            "sample_artifacts": [{"title": "Episode outline", "url": "https://example.test/sample"}],
            "active": True,
            "created_at": "2026-03-09T00:00:00+00:00",
            "updated_at": "2026-03-09T00:00:00+00:00",
            "reputation": {
                "average_rating": 4.8,
                "review_count": 12,
                "completed_tasks": 9,
                "total_earned_sats": 2200,
                "updated_at": "2026-03-09T00:00:00+00:00",
            },
        },
        {
            "account_id": "acct_audio",
            "display_name": "Audio Forge",
            "actor_type": "hybrid",
            "headline": "Voice and audio cleanup",
            "capabilities": ["tts", "audio-editing"],
            "delivery_types": ["mp3"],
            "sample_artifacts": [],
            "active": True,
            "created_at": "2026-03-08T00:00:00+00:00",
            "updated_at": "2026-03-10T00:00:00+00:00",
            "reputation": {
                "average_rating": 4.2,
                "review_count": 3,
                "completed_tasks": 4,
                "total_earned_sats": 5400,
                "updated_at": "2026-03-10T00:00:00+00:00",
            },
        },
        {
            "account_id": "acct_inactive",
            "display_name": "Quiet Archivist",
            "actor_type": "human",
            "headline": "Fact checking",
            "capabilities": ["research"],
            "delivery_types": ["txt"],
            "sample_artifacts": [],
            "active": False,
            "created_at": "2026-03-07T00:00:00+00:00",
            "updated_at": "2026-03-11T00:00:00+00:00",
            "reputation": {
                "average_rating": 5.0,
                "review_count": 1,
                "completed_tasks": 1,
                "total_earned_sats": 100,
                "updated_at": "2026-03-11T00:00:00+00:00",
            },
        },
    ])
    created_task: dict[str, Any] = field(default_factory=lambda: {
        "id": "task_123",
        "buyer_account_id": "acct_buyer",
        "title": "Test task",
        "description": "Test desc",
        "budget_sats": 500,
        "status": "open",
        "quote_count": 0,
        "created_at": "2026-03-09T00:00:00+00:00",
        "updated_at": "2026-03-09T00:00:00+00:00",
    })
    created_quote: dict[str, Any] = field(default_factory=lambda: {
        "id": "quote_123",
        "task_id": "task_123",
        "contractor_account_id": "acct_worker",
        "price_sats": 300,
        "description": "I can do this",
        "status": "pending",
        "created_at": "2026-03-09T00:00:00+00:00",
        "updated_at": "2026-03-09T00:00:00+00:00",
    })
    accept_result: dict[str, Any] = field(default_factory=lambda: {
        "task_id": "task_123",
        "quote_id": "quote_123",
        "status": "in_escrow",
        "escrowed_sats": 300,
    })
    confirm_result: dict[str, Any] = field(default_factory=lambda: {
        "task_id": "task_123",
        "status": "completed",
        "released_sats": 300,
        "contractor_account_id": "acct_worker",
    })
    debit_calls: list[tuple[str, int, str]] = field(default_factory=list)
    credit_calls: list[tuple[str, int]] = field(default_factory=list)

    async def get_account_info(self, account_id: str) -> dict[str, Any]:
        return {"account_id": account_id, "balance_sats": self.me["balance_sats"]}

    async def list_worker_profiles(
        self,
        *,
        active_only: bool = True,
        capability: str | None = None,
        min_rating: float | None = None,
        sort: str = "rating",
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        profiles = [dict(profile) for profile in self.worker_profiles]
        if active_only:
            profiles = [profile for profile in profiles if profile["active"]]
        if capability:
            profiles = [profile for profile in profiles if capability in profile["capabilities"]]
        if min_rating is not None:
            profiles = [profile for profile in profiles if profile["reputation"]["average_rating"] >= min_rating]

        if sort == "rating":
            profiles.sort(
                key=lambda profile: (
                    -profile["reputation"]["average_rating"],
                    -profile["reputation"]["review_count"],
                    profile["updated_at"],
                )
            )
        elif sort == "earned":
            profiles.sort(key=lambda profile: (-profile["reputation"]["total_earned_sats"], profile["updated_at"]))
        elif sort == "recent":
            profiles.sort(key=lambda profile: profile["updated_at"], reverse=True)
        elif sort == "name":
            profiles.sort(key=lambda profile: (profile["display_name"], profile["updated_at"]))

        total = len(profiles)
        profiles = profiles[offset:offset + limit]
        return {"workers": profiles, "total": total, "limit": limit, "offset": offset}

    async def get_worker_profile(self, account_id: str) -> dict[str, Any]:
        if account_id == "missing":
            raise HireNotFound("worker profile not found")
        profile = next((dict(item) for item in self.worker_profiles if item["account_id"] == account_id), dict(self.worker_profile))
        profile["account_id"] = account_id
        return profile

    async def upsert_worker_profile(
        self,
        account_id: str,
        display_name: str,
        actor_type: str,
        headline: str,
        capabilities: list[str],
        delivery_types: list[str],
        sample_artifacts: list[dict[str, Any]],
        active: bool,
    ) -> dict[str, Any]:
        profile = dict(self.worker_profile)
        profile.update({
            "account_id": account_id,
            "display_name": display_name,
            "actor_type": actor_type,
            "headline": headline,
            "capabilities": capabilities,
            "delivery_types": delivery_types,
            "sample_artifacts": sample_artifacts,
            "active": active,
        })
        self.worker_profile = profile
        return profile

    async def create_task(self, buyer_account_id: str, title: str, description: str, budget_sats: int) -> dict[str, Any]:
        task = dict(self.created_task)
        task["buyer_account_id"] = buyer_account_id
        task["title"] = title
        task["description"] = description
        task["budget_sats"] = budget_sats
        return task

    async def list_tasks(self, status: str | None = None) -> list[dict[str, Any]]:
        task = dict(self.created_task)
        if status and task["status"] != status:
            return []
        return [task]

    async def get_task_detail(self, task_id: str) -> dict[str, Any]:
        if task_id == "missing":
            raise HireNotFound("task not found")
        return {
            **self.created_task,
            "id": task_id,
            "quotes": [self.created_quote],
            "deliveries": [],
        }

    async def create_quote(self, task_id: str, contractor_account_id: str, price_sats: int, description: str) -> dict[str, Any]:
        quote = dict(self.created_quote)
        quote["task_id"] = task_id
        quote["contractor_account_id"] = contractor_account_id
        quote["price_sats"] = price_sats
        quote["description"] = description
        return quote

    async def accept_quote(self, task_id: str, quote_id: str, caller_account_id: str) -> dict[str, Any]:
        return dict(self.accept_result)

    async def update_quote(
        self,
        task_id: str,
        quote_id: str,
        caller_account_id: str,
        price_sats: int | None = None,
        description: str | None = None,
    ) -> dict[str, Any]:
        quote = dict(self.created_quote)
        quote["task_id"] = task_id
        quote["id"] = quote_id
        if price_sats is not None:
            quote["price_sats"] = price_sats
        if description is not None:
            quote["description"] = description
        return quote

    async def send_quote_message(self, task_id: str, quote_id: str, sender_account_id: str, body: str) -> dict[str, Any]:
        return {
            "id": 1,
            "task_id": task_id,
            "quote_id": quote_id,
            "sender_account_id": sender_account_id,
            "body": body,
            "created_at": "2026-03-09T00:00:00+00:00",
        }

    async def get_quote_messages(self, task_id: str, quote_id: str, caller_account_id: str, since_id: int = 0) -> list[dict[str, Any]]:
        return [{
            "id": 2,
            "task_id": task_id,
            "quote_id": quote_id,
            "sender_account_id": caller_account_id,
            "body": "hello",
            "created_at": "2026-03-09T00:00:00+00:00",
        }]

    async def create_delivery(
        self,
        task_id: str,
        contractor_account_id: str,
        filename: str,
        content_base64: str,
        notes: str,
    ) -> dict[str, Any]:
        return {
            "id": "delivery_123",
            "task_id": task_id,
            "quote_id": "quote_123",
            "contractor_account_id": contractor_account_id,
            "filename": filename,
            "notes": notes,
            "created_at": "2026-03-09T00:00:00+00:00",
        }

    async def confirm_delivery(self, task_id: str, caller_account_id: str) -> dict[str, Any]:
        return dict(self.confirm_result)

    async def create_task_review(
        self,
        task_id: str,
        buyer_account_id: str,
        rating: int,
        review: str,
    ) -> dict[str, Any]:
        return {
            "task_id": task_id,
            "buyer_account_id": buyer_account_id,
            "contractor_account_id": "acct_worker",
            "rating": rating,
            "review": review,
            "created_at": "2026-03-09T00:00:00+00:00",
            "updated_at": "2026-03-09T00:00:00+00:00",
        }

    async def debit_account(self, account_id: str, amount_sats: int, endpoint: str) -> None:
        self.debit_calls.append((account_id, amount_sats, endpoint))

    async def credit_account(self, account_id: str, amount_sats: int) -> None:
        self.credit_calls.append((account_id, amount_sats))


def _install_hire_store(app_module, monkeypatch, store: StubHireStore) -> StubHireStore:
    monkeypatch.setattr(app_module, "hire_store", store)
    return store


def _install_token_auth(app_module, monkeypatch, *, account_id: str = "acct_buyer") -> None:
    monkeypatch.setattr(app_module.topup_store, "ready", True)

    async def _get_account_id_by_token(token: str) -> str:
        if token != "abl_test":
            raise app_module.TopupInvalidToken()
        return account_id

    async def _debit_token_balance(token: str, amount_sats: int, endpoint: str, amount_usd_micros: int = 0) -> int:
        if token != "abl_test":
            raise app_module.TopupInvalidToken()
        return 1_000 - amount_sats

    monkeypatch.setattr(app_module.topup_store, "get_account_id_by_token", _get_account_id_by_token)
    monkeypatch.setattr(app_module.topup_store, "debit_token_balance", _debit_token_balance)


def test_hire_create_task_without_auth_creates_account_and_402s(client, app_module, monkeypatch):
    store = _install_hire_store(app_module, monkeypatch, StubHireStore())
    monkeypatch.setattr(app_module.topup_store, "ready", True)

    async def _create_account() -> tuple[str, str]:
        return ("acct_new", "abl_new")

    async def _hire_402_challenge(price_sats: int, description: str, account_id: str | None = None, new_token: str | None = None):
        return JSONResponse(
            {
                "status": "payment_required",
                "amount_sats": price_sats,
                "account_id": account_id,
                "token": new_token,
            },
            status_code=402,
        )

    monkeypatch.setattr(app_module.topup_store, "create_account", _create_account)
    monkeypatch.setattr(app_module, "_hire_402_challenge", _hire_402_challenge)

    resp = client.post(
        "/api/v1/ai-for-hire/tasks",
        json={"title": "Need a podcast intro", "description": "short", "budget_sats": 500},
    )

    assert resp.status_code == 402
    body = resp.json()
    assert body["token"] == "abl_new"
    assert body["account_id"] == "acct_new"
    assert body["amount_sats"] == 50
    assert store.debit_calls == []


def test_hire_create_task_with_token_succeeds(client, app_module, monkeypatch):
    _install_hire_store(app_module, monkeypatch, StubHireStore())
    _install_token_auth(app_module, monkeypatch)

    resp = client.post(
        "/api/v1/ai-for-hire/tasks",
        headers={"X-Token": "abl_test"},
        json={"title": "Need scripts", "description": "Egypt history", "budget_sats": 1500},
    )

    assert resp.status_code == 201
    body = resp.json()
    assert body["buyer_account_id"] == "acct_buyer"
    assert body["title"] == "Need scripts"
    assert body["budget_sats"] == 1500


def test_hire_list_workers_returns_profiles(client, app_module, monkeypatch):
    _install_hire_store(app_module, monkeypatch, StubHireStore())

    resp = client.get("/api/v1/ai-for-hire/workers")

    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 2
    assert body["limit"] == 50
    assert body["offset"] == 0
    assert len(body["workers"]) == 2
    assert body["workers"][0]["display_name"] == "Egypt Script Agent"


def test_hire_list_workers_filters_by_capability_and_min_rating(client, app_module, monkeypatch):
    _install_hire_store(app_module, monkeypatch, StubHireStore())

    resp = client.get("/api/v1/ai-for-hire/workers?capability=research&min_rating=4.5")

    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 1
    assert [worker["account_id"] for worker in body["workers"]] == ["acct_worker"]


def test_hire_list_workers_sorts_by_earned_and_paginates(client, app_module, monkeypatch):
    _install_hire_store(app_module, monkeypatch, StubHireStore())

    resp = client.get("/api/v1/ai-for-hire/workers?sort=earned&limit=1&offset=0")

    assert resp.status_code == 200
    body = resp.json()
    assert body["total"] == 2
    assert body["limit"] == 1
    assert body["offset"] == 0
    assert [worker["account_id"] for worker in body["workers"]] == ["acct_audio"]


def test_hire_list_workers_sorts_by_name(client, app_module, monkeypatch):
    _install_hire_store(app_module, monkeypatch, StubHireStore())

    resp = client.get("/api/v1/ai-for-hire/workers?sort=name")

    assert resp.status_code == 200
    body = resp.json()
    assert [worker["display_name"] for worker in body["workers"]] == ["Audio Forge", "Egypt Script Agent"]


def test_hire_list_workers_rejects_invalid_sort(client, app_module, monkeypatch):
    _install_hire_store(app_module, monkeypatch, StubHireStore())

    resp = client.get("/api/v1/ai-for-hire/workers?sort=score")

    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "invalid_request"


def test_hire_get_worker_missing_returns_404(client, app_module, monkeypatch):
    _install_hire_store(app_module, monkeypatch, StubHireStore())

    resp = client.get("/api/v1/ai-for-hire/workers/missing")

    assert resp.status_code == 404
    assert resp.json()["error"]["code"] == "not_found"


def test_hire_upsert_my_profile_with_token_succeeds(client, app_module, monkeypatch):
    _install_hire_store(app_module, monkeypatch, StubHireStore())
    _install_token_auth(app_module, monkeypatch)

    resp = client.put(
        "/api/v1/ai-for-hire/me/profile",
        headers={"X-Token": "abl_test"},
        json={
            "display_name": "Podcast Voice Agent",
            "actor_type": "agent",
            "headline": "Turns scripts into narrated audio",
            "capabilities": ["tts", "audio-editing"],
            "delivery_types": ["mp3", "wav"],
            "sample_artifacts": [{"title": "Sample clip"}],
            "active": True,
        },
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["account_id"] == "acct_buyer"
    assert body["display_name"] == "Podcast Voice Agent"
    assert body["delivery_types"] == ["mp3", "wav"]


def test_hire_upsert_my_profile_rejects_invalid_actor_type(client, app_module, monkeypatch):
    _install_hire_store(app_module, monkeypatch, StubHireStore())
    _install_token_auth(app_module, monkeypatch)

    resp = client.put(
        "/api/v1/ai-for-hire/me/profile",
        headers={"X-Token": "abl_test"},
        json={
            "display_name": "Bad Profile",
            "actor_type": "robot",
            "headline": "bad",
            "capabilities": [],
            "delivery_types": [],
            "sample_artifacts": [],
            "active": True,
        },
    )

    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "invalid_field"


def test_hire_create_quote_forbidden_maps_to_403(client, app_module, monkeypatch):
    store = _install_hire_store(app_module, monkeypatch, StubHireStore())
    _install_token_auth(app_module, monkeypatch, account_id="acct_worker")

    async def _create_quote(task_id: str, contractor_account_id: str, price_sats: int, description: str) -> dict[str, Any]:
        raise HireForbidden("cannot quote on your own task")

    store.create_quote = _create_quote  # type: ignore[method-assign]

    resp = client.post(
        "/api/v1/ai-for-hire/tasks/task_123/quotes",
        headers={"X-Token": "abl_test"},
        json={"price_sats": 300, "description": "I can do it"},
    )

    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "forbidden"


def test_hire_accept_quote_insufficient_balance_returns_402(client, app_module, monkeypatch):
    store = _install_hire_store(app_module, monkeypatch, StubHireStore())
    _install_token_auth(app_module, monkeypatch)

    async def _accept_quote(task_id: str, quote_id: str, caller_account_id: str) -> dict[str, Any]:
        raise HireInsufficientBalance(balance_sats=10, required_sats=300)

    async def _hire_402_challenge(price_sats: int, description: str, account_id: str | None = None, new_token: str | None = None):
        return JSONResponse(
            {"status": "payment_required", "amount_sats": price_sats, "account_id": account_id},
            status_code=402,
        )

    store.accept_quote = _accept_quote  # type: ignore[method-assign]
    monkeypatch.setattr(app_module, "_hire_402_challenge", _hire_402_challenge)

    resp = client.post(
        "/api/v1/ai-for-hire/tasks/task_123/quotes/quote_123/accept",
        headers={"X-Token": "abl_test"},
    )

    assert resp.status_code == 402
    body = resp.json()
    assert body["amount_sats"] == 300
    assert body["account_id"] == "acct_buyer"


def test_hire_update_quote_invalid_state_maps_to_409(client, app_module, monkeypatch):
    store = _install_hire_store(app_module, monkeypatch, StubHireStore())
    _install_token_auth(app_module, monkeypatch, account_id="acct_worker")

    async def _update_quote(*args, **kwargs) -> dict[str, Any]:
        raise HireInvalidState("can only update pending quotes")

    store.update_quote = _update_quote  # type: ignore[method-assign]

    resp = client.patch(
        "/api/v1/ai-for-hire/tasks/task_123/quotes/quote_123",
        headers={"X-Token": "abl_test"},
        json={"price_sats": 200},
    )

    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "invalid_state"


def test_hire_get_messages_forbidden_maps_to_403(client, app_module, monkeypatch):
    store = _install_hire_store(app_module, monkeypatch, StubHireStore())
    _install_token_auth(app_module, monkeypatch, account_id="acct_outsider")

    async def _get_quote_messages(task_id: str, quote_id: str, caller_account_id: str, since_id: int = 0) -> list[dict[str, Any]]:
        raise HireForbidden("only the buyer or contractor can read this quote's messages")

    store.get_quote_messages = _get_quote_messages  # type: ignore[method-assign]

    resp = client.get(
        "/api/v1/ai-for-hire/tasks/task_123/quotes/quote_123/messages",
        headers={"X-Token": "abl_test"},
    )

    assert resp.status_code == 403
    assert resp.json()["error"]["code"] == "forbidden"


def test_hire_deliver_invalid_state_maps_to_409(client, app_module, monkeypatch):
    store = _install_hire_store(app_module, monkeypatch, StubHireStore())
    _install_token_auth(app_module, monkeypatch, account_id="acct_worker")

    async def _create_delivery(*args, **kwargs) -> dict[str, Any]:
        raise HireInvalidState("task is not in escrow")

    store.create_delivery = _create_delivery  # type: ignore[method-assign]

    resp = client.post(
        "/api/v1/ai-for-hire/tasks/task_123/deliver",
        headers={"X-Token": "abl_test"},
        json={"filename": "script.txt", "content_base64": "Zm9v", "notes": "done"},
    )

    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "invalid_state"


def test_hire_confirm_success_returns_release_summary(client, app_module, monkeypatch):
    _install_hire_store(app_module, monkeypatch, StubHireStore())
    _install_token_auth(app_module, monkeypatch)

    resp = client.post(
        "/api/v1/ai-for-hire/tasks/task_123/confirm",
        headers={"X-Token": "abl_test"},
    )

    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "completed"
    assert body["released_sats"] == 300
    assert body["contractor_account_id"] == "acct_worker"


def test_hire_review_success_returns_review(client, app_module, monkeypatch):
    _install_hire_store(app_module, monkeypatch, StubHireStore())
    _install_token_auth(app_module, monkeypatch)

    resp = client.post(
        "/api/v1/ai-for-hire/tasks/task_123/review",
        headers={"X-Token": "abl_test"},
        json={"rating": 5, "review": "Fast and accurate"},
    )

    assert resp.status_code == 201
    body = resp.json()
    assert body["rating"] == 5
    assert body["review"] == "Fast and accurate"


def test_hire_review_rejects_invalid_rating(client, app_module, monkeypatch):
    _install_hire_store(app_module, monkeypatch, StubHireStore())
    _install_token_auth(app_module, monkeypatch)

    resp = client.post(
        "/api/v1/ai-for-hire/tasks/task_123/review",
        headers={"X-Token": "abl_test"},
        json={"rating": 8, "review": "bad"},
    )

    assert resp.status_code == 400
    assert resp.json()["error"]["code"] == "invalid_field"


def test_hire_collect_refunds_on_payment_failure(client, app_module, monkeypatch):
    store = _install_hire_store(app_module, monkeypatch, StubHireStore())
    _install_token_auth(app_module, monkeypatch)

    async def _pay_invoice(bolt11: str) -> dict[str, Any]:
        raise PhoenixError("invoice failed")

    monkeypatch.setattr(app_module.phoenix_client, "pay_invoice", _pay_invoice)

    resp = client.post(
        "/api/v1/ai-for-hire/collect",
        headers={"X-Token": "abl_test"},
        json={"invoice": "lnbc1testinvoice", "amount_sats": 250},
    )

    assert resp.status_code == 502
    assert resp.json()["error"]["code"] == "payment_failed"
    assert store.debit_calls == [("acct_buyer", 250, "hire:collect")]
    assert store.credit_calls == [("acct_buyer", 250)]
