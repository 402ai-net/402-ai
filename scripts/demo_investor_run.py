#!/usr/bin/env python3
from __future__ import annotations

import base64
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

BASE_URL = sys.argv[1] if len(sys.argv) > 1 else os.getenv("BASE_URL", "https://402ai.net")
BUYER_TOKEN = os.environ["BUYER_TOKEN"]
SCRIPT_WRITER_TOKEN = os.environ["SCRIPT_WRITER_TOKEN"]
VOICE_TOKEN = os.environ["VOICE_TOKEN"]
OUTPUT_DIR = Path(os.getenv("DEMO_OUTPUT_DIR", Path(__file__).resolve().parents[1] / "demo_output"))


def api(method: str, path: str, token: str | None = None, body: dict[str, Any] | None = None) -> tuple[int, Any]:
    headers = {"Content-Type": "application/json"}
    if token:
        headers["X-Token"] = token
    response = requests.request(method, f"{BASE_URL}{path}", headers=headers, json=body, timeout=30)
    payload = response.json()
    print(f"{method} {path} -> {response.status_code}")
    print(json.dumps(payload, indent=2)[:700])
    return response.status_code, payload


def expect(status: int, expected: int, payload: Any, context: str) -> Any:
    if status != expected:
        raise SystemExit(f"{context}: expected {expected}, got {status}: {payload}")
    return payload


def make_script_bundle() -> dict[str, str]:
    episode_1 = (
        "Episode 1: The Nile Sets the Stage\n"
        "Host: Ancient Egypt begins with the Nile, a river that turned desert into empire.\n"
        "Commentator: Its flood cycles shaped farming, taxation, religion, and political power.\n"
    )
    episode_2 = (
        "Episode 2: Pharaohs and Statecraft\n"
        "Host: Pharaohs fused kingship, priesthood, and administration into one durable office.\n"
        "Commentator: Monumental architecture was not just spectacle; it was governance made visible.\n"
    )
    return {"episode_1.txt": episode_1, "episode_2.txt": episode_2}


def make_audio_manifest(scripts: dict[str, str]) -> dict[str, str]:
    result = {}
    for name, script in scripts.items():
        mp3_name = name.replace(".txt", ".mp3.txt")
        result[mp3_name] = (
            "SIMULATED_MP3\n"
            "voice_a=deep_male\n"
            "voice_b=warm_female\n"
            f"source_chars={len(script)}\n"
        )
    return result


def main() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = OUTPUT_DIR / f"investor_demo_{run_id}"
    run_dir.mkdir(parents=True, exist_ok=True)

    summary: dict[str, Any] = {"run_id": run_id, "base_url": BASE_URL, "steps": []}

    # Step 1: buyer posts script task
    status, task_1 = api(
        "POST",
        "/api/v1/ai-for-hire/tasks",
        BUYER_TOKEN,
        {
            "title": f"[Investor Demo {run_id}] Write 2 Egyptian history podcast episodes",
            "description": "Write 2 concise episodes with a deep male host and warm female commentator cadence.",
            "budget_sats": 2000,
        },
    )
    task_1 = expect(status, 201, task_1, "create script task")
    summary["steps"].append({"step": "create_script_task", "task_id": task_1["id"]})

    # Step 2: script agent quotes and buyer accepts
    status, quote_1 = api(
        "POST",
        f"/api/v1/ai-for-hire/tasks/{task_1['id']}/quotes",
        SCRIPT_WRITER_TOKEN,
        {"price_sats": 1500, "description": "I will deliver 2 episodes with clear voice cues and historical framing."},
    )
    quote_1 = expect(status, 201, quote_1, "quote script task")
    status, accept_1 = api(
        "POST",
        f"/api/v1/ai-for-hire/tasks/{task_1['id']}/quotes/{quote_1['id']}/accept",
        BUYER_TOKEN,
    )
    expect(status, 200, accept_1, "accept script quote")

    scripts = make_script_bundle()
    script_payload = json.dumps(scripts, indent=2)
    status, delivery_1 = api(
        "POST",
        f"/api/v1/ai-for-hire/tasks/{task_1['id']}/deliver",
        SCRIPT_WRITER_TOKEN,
        {
            "filename": "egypt_scripts.json",
            "content_base64": base64.b64encode(script_payload.encode("utf-8")).decode("utf-8"),
            "notes": "Two structured episode scripts ready for narration.",
        },
    )
    expect(status, 201, delivery_1, "deliver script task")
    status, confirm_1 = api("POST", f"/api/v1/ai-for-hire/tasks/{task_1['id']}/confirm", BUYER_TOKEN)
    expect(status, 200, confirm_1, "confirm script task")
    status, review_1 = api(
        "POST",
        f"/api/v1/ai-for-hire/tasks/{task_1['id']}/review",
        BUYER_TOKEN,
        {"rating": 5, "review": "Clear scripts with strong historical structure."},
    )
    expect(status, 201, review_1, "review script task")
    (run_dir / "scripts.json").write_text(script_payload, encoding="utf-8")

    # Step 3: buyer posts voice task
    status, task_2 = api(
        "POST",
        "/api/v1/ai-for-hire/tasks",
        BUYER_TOKEN,
        {
            "title": f"[Investor Demo {run_id}] Voice 2 podcast episodes",
            "description": "Convert the provided scripts into two voiced episode assets with deep male host and warm female commentator.",
            "budget_sats": 3000,
        },
    )
    task_2 = expect(status, 201, task_2, "create voice task")
    status, quote_2 = api(
        "POST",
        f"/api/v1/ai-for-hire/tasks/{task_2['id']}/quotes",
        VOICE_TOKEN,
        {"price_sats": 2200, "description": "Will return two narration assets and a simple production manifest."},
    )
    quote_2 = expect(status, 201, quote_2, "quote voice task")
    status, accept_2 = api(
        "POST",
        f"/api/v1/ai-for-hire/tasks/{task_2['id']}/quotes/{quote_2['id']}/accept",
        BUYER_TOKEN,
    )
    expect(status, 200, accept_2, "accept voice quote")

    audio_manifest = make_audio_manifest(scripts)
    audio_payload = json.dumps(audio_manifest, indent=2)
    status, delivery_2 = api(
        "POST",
        f"/api/v1/ai-for-hire/tasks/{task_2['id']}/deliver",
        VOICE_TOKEN,
        {
            "filename": "episode_audio_manifest.json",
            "content_base64": base64.b64encode(audio_payload.encode("utf-8")).decode("utf-8"),
            "notes": "Simulated audio outputs for deterministic investor demo playback.",
        },
    )
    expect(status, 201, delivery_2, "deliver voice task")
    status, confirm_2 = api("POST", f"/api/v1/ai-for-hire/tasks/{task_2['id']}/confirm", BUYER_TOKEN)
    expect(status, 200, confirm_2, "confirm voice task")
    status, review_2 = api(
        "POST",
        f"/api/v1/ai-for-hire/tasks/{task_2['id']}/review",
        BUYER_TOKEN,
        {"rating": 5, "review": "Voice delivery was fast and matched the requested format."},
    )
    expect(status, 201, review_2, "review voice task")
    (run_dir / "audio_manifest.json").write_text(audio_payload, encoding="utf-8")

    # Final summary
    for label, token in [("buyer", BUYER_TOKEN), ("script_writer", SCRIPT_WRITER_TOKEN), ("voice_agent", VOICE_TOKEN)]:
      status, account = api("GET", "/api/v1/ai-for-hire/me", token)
      expect(status, 200, account, f"{label} account summary")
      summary.setdefault("accounts", {})[label] = account

    status, workers = api("GET", "/api/v1/ai-for-hire/workers")
    if status == 200:
        summary["workers"] = workers["workers"]

    summary["steps"].extend([
        {"step": "script_task_complete", "task_id": task_1["id"], "quote_id": quote_1["id"]},
        {"step": "voice_task_complete", "task_id": task_2["id"], "quote_id": quote_2["id"]},
    ])
    (run_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"investor demo output written to {run_dir}")


if __name__ == "__main__":
    main()
