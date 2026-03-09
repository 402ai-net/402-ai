#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any
from urllib.request import urlopen

OPENROUTER_MODELS_URL = "https://openrouter.ai/api/v1/models"

ALLOWED_PREFIXES = (
    "google/",
    "meta-llama/",
    "mistralai/",
    "deepseek/",
    "cohere/",
    "perplexity/",
    "qwen/",
    "openai/",
    "anthropic/",
    "x-ai/",
    "moonshotai/",
    "minimax/",
    "nousresearch/",
)


def _to_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def fetch_models(timeout: int = 20) -> list[dict[str, Any]]:
    with urlopen(OPENROUTER_MODELS_URL, timeout=timeout) as response:
        if response.status != 200:
            raise RuntimeError(f"openrouter returned status {response.status}")
        body = json.loads(response.read().decode("utf-8"))
    data = body.get("data", [])
    if not isinstance(data, list):
        raise RuntimeError("unexpected OpenRouter models payload shape")
    return data


def select_models(rows: list[dict[str, Any]], limit: int) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []
    for row in rows:
        model_id = str(row.get("id", "")).strip()
        if not model_id:
            continue
        if not model_id.startswith(ALLOWED_PREFIXES):
            continue

        pricing = row.get("pricing", {}) or {}
        prompt = _to_float(pricing.get("prompt"))
        completion = _to_float(pricing.get("completion"))
        if prompt <= 0 and completion <= 0:
            continue

        context_len = int(row.get("context_length") or 0)
        candidates.append(
            {
                "id": model_id,
                "prompt_per_token_usd": prompt,
                "completion_per_token_usd": completion if completion > 0 else prompt,
                "context_length": context_len,
            }
        )

    # Prefer cheaper models first for broad catalog coverage, then longer context.
    candidates.sort(
        key=lambda x: (
            x["prompt_per_token_usd"] + x["completion_per_token_usd"],
            -x["context_length"],
            x["id"],
        )
    )

    dedup: dict[str, dict[str, Any]] = {}
    for item in candidates:
        dedup.setdefault(item["id"], item)

    selected = list(dedup.values())[:limit]
    selected.sort(key=lambda x: x["id"])
    return selected


def build_config_block(models: list[dict[str, Any]]) -> str:
    lines = []
    for item in models:
        lines.append(f'          "{item["id"]}":')
        lines.append("            max_output_tokens: 4000")
    lines.append("          _default:")
    lines.append("            max_output_tokens: 4000")
    return "\n".join(lines)


def build_pricing_block(models: list[dict[str, Any]]) -> str:
    lines = []
    for item in models:
        in_rate = item["prompt_per_token_usd"] * 1_000_000
        out_rate = item["completion_per_token_usd"] * 1_000_000
        lines.append(
            f'  "{item["id"]}": {{ input: {in_rate:.4f}, output: {out_rate:.4f} }}'
        )
    return "\n".join(lines)


def replace_between_markers(text: str, begin_marker: str, end_marker: str, new_block: str) -> str:
    begin_idx = text.find(begin_marker)
    end_idx = text.find(end_marker)
    if begin_idx < 0 or end_idx < 0 or end_idx <= begin_idx:
        raise RuntimeError(f"could not find marker range: {begin_marker} .. {end_marker}")
    begin_line_end = text.find("\n", begin_idx)
    if begin_line_end < 0:
        raise RuntimeError(f"invalid begin marker placement: {begin_marker}")
    return text[: begin_line_end + 1] + new_block + "\n" + text[end_idx:]


def update_file(path: Path, begin_marker: str, end_marker: str, block: str) -> None:
    src = path.read_text(encoding="utf-8")
    out = replace_between_markers(src, begin_marker, end_marker, block)
    path.write_text(out, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description="Sync OpenRouter models into config/pricing.")
    parser.add_argument("--limit", type=int, default=110, help="Number of models to include.")
    parser.add_argument("--config", type=Path, default=Path("config.yaml"))
    parser.add_argument("--pricing", type=Path, default=Path("pricing.yaml"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    rows = fetch_models()
    selected = select_models(rows, args.limit)
    if len(selected) < 100:
        raise RuntimeError(f"selected only {len(selected)} models; expected >= 100")

    config_block = build_config_block(selected)
    pricing_block = build_pricing_block(selected)

    if args.dry_run:
        print(json.dumps({"selected": len(selected), "first": selected[0]["id"], "last": selected[-1]["id"]}))
        return

    update_file(
        args.config,
        "# BEGIN AUTO_OPENROUTER_MODELS",
        "# END AUTO_OPENROUTER_MODELS",
        config_block,
    )
    update_file(
        args.pricing,
        "# BEGIN AUTO_OPENROUTER_RATES",
        "# END AUTO_OPENROUTER_RATES",
        pricing_block,
    )
    print(f"updated {args.config} and {args.pricing} with {len(selected)} models")


if __name__ == "__main__":
    main()
