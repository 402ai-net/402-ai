from __future__ import annotations

import time
import sys
from pathlib import Path
from typing import Iterator

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture
def app_module(monkeypatch):
    import server

    async def _noop() -> None:
        return None

    monkeypatch.setattr(server.topup_store, "startup", _noop)
    monkeypatch.setattr(server.topup_store, "shutdown", _noop)
    monkeypatch.setattr(server.topup_store, "enabled", False)
    monkeypatch.setattr(server.topup_store, "ready", False)
    monkeypatch.setattr(server, "_btc_usd_price", 100000.0)
    monkeypatch.setattr(server, "_btc_usd_updated_at", time.time())
    return server


@pytest.fixture
def client(app_module) -> Iterator[TestClient]:
    with TestClient(app_module.app) as test_client:
        yield test_client
