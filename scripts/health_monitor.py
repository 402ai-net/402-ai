#!/usr/bin/env python3
from __future__ import annotations

import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import requests
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
load_dotenv(ROOT / ".env.secrets")
load_dotenv(ROOT / ".env")

HEALTH_URL = os.getenv("HEALTH_URL", "https://402ai.net/api/v1/health").strip()
CHECK_INTERVAL_SECONDS = int(os.getenv("HEALTH_CHECK_INTERVAL_SECONDS", "60"))
ALERT_COOLDOWN_SECONDS = int(os.getenv("HEALTH_ALERT_COOLDOWN_SECONDS", "900"))
ALERT_TELEGRAM_TOKEN = os.getenv("ALERT_TELEGRAM_TOKEN", "").strip()
ALERT_TELEGRAM_CHAT_ID = os.getenv("ALERT_TELEGRAM_CHAT_ID", "").strip()

_last_alert_ts: float = 0.0


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _send_alert(message: str) -> None:
    global _last_alert_ts
    if not ALERT_TELEGRAM_TOKEN or not ALERT_TELEGRAM_CHAT_ID:
        print(f"[{_now()}] alert_skipped_no_telegram_config: {message}", flush=True)
        return

    now_ts = time.time()
    if now_ts - _last_alert_ts < ALERT_COOLDOWN_SECONDS:
        print(f"[{_now()}] alert_suppressed_cooldown: {message}", flush=True)
        return

    _last_alert_ts = now_ts
    url = f"https://api.telegram.org/bot{ALERT_TELEGRAM_TOKEN}/sendMessage"
    payload = {"chat_id": ALERT_TELEGRAM_CHAT_ID, "text": message, "disable_web_page_preview": True}
    try:
        resp = requests.post(url, json=payload, timeout=10)
        resp.raise_for_status()
    except Exception as exc:  # noqa: BLE001
        print(f"[{_now()}] alert_send_failed: {exc}", flush=True)


def _check_health() -> tuple[bool, Optional[str]]:
    try:
        resp = requests.get(HEALTH_URL, timeout=10)
    except Exception as exc:  # noqa: BLE001
        return False, f"request_failed: {exc}"

    if resp.status_code != 200:
        return False, f"status={resp.status_code} body={resp.text[:200]}"

    try:
        body = resp.json()
    except Exception as exc:  # noqa: BLE001
        return False, f"invalid_json: {exc}"

    if body.get("status") != "ok":
        return False, f"status_field={body.get('status')}"

    return True, None


def main() -> None:
    print(f"[{_now()}] health_monitor_start url={HEALTH_URL}", flush=True)
    while True:
        ok, reason = _check_health()
        if ok:
            print(f"[{_now()}] health_ok", flush=True)
        else:
            msg = f"[402ai health alert] {HEALTH_URL} failing: {reason}"
            print(f"[{_now()}] health_failed {reason}", flush=True)
            _send_alert(msg)
        time.sleep(CHECK_INTERVAL_SECONDS)


if __name__ == "__main__":
    main()
