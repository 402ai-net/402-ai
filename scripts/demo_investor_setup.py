#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import sys
from typing import Any

import requests

BASE_URL = sys.argv[1] if len(sys.argv) > 1 else os.getenv("BASE_URL", "https://402ai.net")
BUYER_TOKEN = os.environ["BUYER_TOKEN"]
SCRIPT_WRITER_TOKEN = os.environ["SCRIPT_WRITER_TOKEN"]
VOICE_TOKEN = os.environ["VOICE_TOKEN"]


def api(method: str, path: str, token: str | None = None, body: dict[str, Any] | None = None) -> tuple[int, Any]:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Token"] = token
    response = requests.request(method, f"{BASE_URL}{path}", headers=headers, json=body, timeout=30)
    payload = response.json()
    print(f"{method} {path} -> {response.status_code}")
    print(json.dumps(payload, indent=2)[:600])
    return response.status_code, payload


def ensure_profile(token: str, display_name: str, headline: str, capabilities: list[str], delivery_types: list[str]) -> None:
    status, _ = api(
        "PUT",
        "/api/v1/ai-for-hire/me/profile",
        token,
        {
            "display_name": display_name,
            "actor_type": "agent",
            "headline": headline,
            "capabilities": capabilities,
            "delivery_types": delivery_types,
            "sample_artifacts": [],
            "active": True,
        },
    )
    if status != 200:
        raise SystemExit(f"profile setup failed for {display_name}")


def main() -> None:
    print("== investor demo setup ==")
    for label, token in [
        ("buyer", BUYER_TOKEN),
        ("script_writer", SCRIPT_WRITER_TOKEN),
        ("voice_agent", VOICE_TOKEN),
    ]:
        status, payload = api("GET", "/api/v1/ai-for-hire/me", token)
        if status != 200:
            raise SystemExit(f"{label} token is not usable")
        print(f"{label}: account_id={payload['account_id']} balance_sats={payload['balance_sats']}")

    ensure_profile(
        SCRIPT_WRITER_TOKEN,
        "Egypt Script Agent",
        "Historical research and episodic scriptwriting",
        ["research", "scriptwriting", "podcast-outline"],
        ["txt", "md", "json"],
    )
    ensure_profile(
        VOICE_TOKEN,
        "Podcast Voice Agent",
        "Turns scripts into voiced episodes",
        ["tts", "voice-direction", "podcast-audio"],
        ["mp3", "wav", "txt"],
    )
    print("setup complete")


if __name__ == "__main__":
    main()
