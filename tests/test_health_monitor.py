from __future__ import annotations

import types

import pytest

from scripts import health_monitor


class _Resp:
    def __init__(self, status_code: int, body: dict | None = None, text: str = "") -> None:
        self.status_code = status_code
        self._body = body or {}
        self.text = text

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"http {self.status_code}")


def test_check_health_ok(monkeypatch):
    def _get(url: str, timeout: int):
        return _Resp(200, {"status": "ok"})

    monkeypatch.setattr(health_monitor.requests, "get", _get)
    ok, reason = health_monitor._check_health()
    assert ok is True
    assert reason is None


def test_check_health_non_200(monkeypatch):
    def _get(url: str, timeout: int):
        return _Resp(503, text="down")

    monkeypatch.setattr(health_monitor.requests, "get", _get)
    ok, reason = health_monitor._check_health()
    assert ok is False
    assert "status=503" in str(reason)


def test_send_alert_skips_when_unconfigured(monkeypatch):
    monkeypatch.setattr(health_monitor, "ALERT_TELEGRAM_TOKEN", "")
    monkeypatch.setattr(health_monitor, "ALERT_TELEGRAM_CHAT_ID", "")
    health_monitor._send_alert("test message")


def test_send_alert_posts_when_configured(monkeypatch):
    posted = {"count": 0}
    monkeypatch.setattr(health_monitor, "ALERT_TELEGRAM_TOKEN", "token")
    monkeypatch.setattr(health_monitor, "ALERT_TELEGRAM_CHAT_ID", "chat")
    monkeypatch.setattr(health_monitor, "_last_alert_ts", 0.0)
    monkeypatch.setattr(health_monitor, "ALERT_COOLDOWN_SECONDS", 0)

    def _post(url: str, json: dict, timeout: int):
        posted["count"] += 1
        return _Resp(200, {})

    monkeypatch.setattr(health_monitor.requests, "post", _post)
    health_monitor._send_alert("monitor failure")
    assert posted["count"] == 1
