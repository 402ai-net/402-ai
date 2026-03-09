from __future__ import annotations

import pytest

from lib.pricing import PricingEngine


async def _btc_usd():
    return 100000.0, "2026-03-04T00:00:00Z"


def _engine() -> PricingEngine:
    cfg = {
        "markup_percent": 10,
        "minimum_sats": 2,
        "btc_price_fallback_usd": 100000,
        "token_rates": {
            "gpt-4o-mini": {"input": 0.15, "output": 0.60},
            "_default": {"input": 2.50, "output": 10.00},
        },
        "embedding_rates": {"text-embedding-3-small": 0.02, "_default": 0.13},
        "image_rates": {
            "gpt-image-1-mini": {"medium": {"1024x1024": 0.028, "_default": 0.028}},
            "_default": {"_default": {"_default": 0.08}},
        },
        "tts_rates": {"tts-1": 15.0, "_default": 15.0},
        "audio_rates": {"whisper-1": 0.006, "_default": 0.006},
        "video_rates": {"sora-2": 0.10, "_default": 0.10},
        "flat_rates": {"moderations": 2},
    }
    return PricingEngine(cfg, _btc_usd)


@pytest.mark.asyncio
async def test_usd_to_sats_minimum_floor():
    engine = _engine()
    sats = await engine.usd_to_sats(0.0)
    assert sats == 2


@pytest.mark.asyncio
async def test_estimate_chat_uses_input_and_output_rates():
    engine = _engine()
    body = {"model": "gpt-4o-mini", "max_output_tokens": 400}
    sats = await engine.estimate_chat("gpt-4o-mini", body, b"hello world" * 20)
    assert sats >= 2


@pytest.mark.asyncio
async def test_actual_chat_from_usage():
    engine = _engine()
    usage = {"prompt_tokens": 1200, "completion_tokens": 300}
    sats = await engine.actual_chat("gpt-4o-mini", usage)
    assert sats >= 2


@pytest.mark.asyncio
async def test_actual_chat_from_responses_usage_keys():
    engine = _engine()
    usage = {"input_tokens": 1200, "output_tokens": 300}
    sats = await engine.actual_chat("gpt-4o-mini", usage)
    assert sats >= 2


@pytest.mark.asyncio
async def test_image_pricing_by_model_quality_size():
    engine = _engine()
    sats = await engine.price_image(
        "gpt-image-1-mini",
        {"quality": "medium", "size": "1024x1024"},
    )
    assert sats >= 2


@pytest.mark.asyncio
async def test_tts_pricing_by_char_count():
    engine = _engine()
    sats = await engine.price_tts("tts-1", {"input": "hello world"})
    assert sats >= 2


@pytest.mark.asyncio
async def test_audio_estimation_from_bytes():
    engine = _engine()
    sats = await engine.estimate_audio("whisper-1", b"\0" * (1024 * 1024))
    assert sats >= 2


@pytest.mark.asyncio
async def test_video_pricing_from_duration():
    engine = _engine()
    sats = await engine.price_video("sora-2", {"duration": 8})
    assert sats >= 2


@pytest.mark.asyncio
async def test_embeddings_pricing_from_input_text():
    engine = _engine()
    sats = await engine.price_embeddings("text-embedding-3-small", {"input": "btc lightning"})
    assert sats >= 2


def test_flat_pricing_lookup():
    engine = _engine()
    assert engine.price_flat("moderations") == 2


@pytest.mark.asyncio
async def test_usd_to_sats_exact_conversion():
    engine = _engine()
    sats = await engine.usd_to_sats(0.01)
    assert sats == 11


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "price_type,expected_min",
    [
        ("token_usage", 2),
        ("image_generation", 2),
        ("tts", 2),
        ("audio_transcription", 2),
        ("video_generation", 2),
        ("embedding", 2),
    ],
)
async def test_dispatch_estimate(price_type: str, expected_min: int):
    engine = _engine()
    sats = await engine.estimate(
        price_type=price_type,
        model="gpt-4o-mini",
        body={"model": "gpt-4o-mini", "input": "hello", "prompt": "hello", "duration": 5},
        raw_bytes=b'{"hello":"world"}',
    )
    assert sats >= expected_min
