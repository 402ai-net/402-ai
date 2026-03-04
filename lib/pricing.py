"""Usage-based pricing engine for 402ai.

Converts upstream USD costs to satoshis with configurable markup,
using live BTC/USD price. Each endpoint type has its own pricing strategy.
"""

from __future__ import annotations

import math
from typing import Any, Awaitable, Callable, Dict, Optional, Tuple


class PricingEngine:
    """Calculates satoshi prices from upstream USD rates + markup."""

    def __init__(
        self,
        config: Dict[str, Any],
        get_btc_usd: Callable[[], Awaitable[Tuple[Optional[float], Optional[str]]]],
    ) -> None:
        self._config = config
        self._get_btc_usd = get_btc_usd
        self._markup = float(config.get("markup_percent", 10)) / 100.0
        self._minimum_sats = int(config.get("minimum_sats", 2))
        self._fallback_btc_usd = float(config.get("btc_price_fallback_usd", 100_000))

        self._token_rates: Dict[str, Dict[str, float]] = config.get("token_rates", {})
        self._embedding_rates: Dict[str, Any] = config.get("embedding_rates", {})
        self._image_rates: Dict[str, Any] = config.get("image_rates", {})
        self._tts_rates: Dict[str, float] = config.get("tts_rates", {})
        self._audio_rates: Dict[str, float] = config.get("audio_rates", {})
        self._video_rates: Dict[str, float] = config.get("video_rates", {})
        self._flat_rates: Dict[str, int] = config.get("flat_rates", {})

    # ── Core USD → sats conversion ─────────────────────────────────

    async def _btc_usd(self) -> float:
        price, _ = await self._get_btc_usd()
        if price is not None and price > 0:
            return price
        return self._fallback_btc_usd

    async def usd_to_sats(self, usd: float) -> int:
        """Convert USD to sats: ceil((usd / btc_usd) * 1e8 * (1 + markup)), floor at minimum_sats."""
        if usd <= 0:
            return self._minimum_sats
        btc_usd = await self._btc_usd()
        raw_sats = (usd / btc_usd) * 1e8 * (1.0 + self._markup)
        return max(self._minimum_sats, math.ceil(raw_sats))

    # ── Token rate lookup ──────────────────────────────────────────

    def _get_token_rate(self, model: str) -> Dict[str, float]:
        rate = self._token_rates.get(model)
        if rate is None:
            rate = self._token_rates.get("_default", {"input": 2.50, "output": 10.00})
        return rate

    # ── Chat / Responses (token-based) ─────────────────────────────

    async def estimate_chat(self, model: str, body: Dict[str, Any], raw_bytes: bytes) -> int:
        """Estimate cost for chat completions / responses API.

        Uses len(raw_bytes)/4 as input token heuristic + max_output_tokens × output rate.
        The max_output_tokens should already be capped by _apply_output_token_cap.
        """
        rate = self._get_token_rate(model)
        input_rate = rate.get("input", 2.50)  # USD per 1M tokens
        output_rate = rate.get("output", 10.00)

        # Input: raw request bytes / 4 ≈ tokens (conservative heuristic)
        estimated_input_tokens = len(raw_bytes) / 4.0

        # Output: use max_output_tokens from body (already capped by server)
        max_output = body.get("max_output_tokens") or body.get("max_tokens") or body.get("max_completion_tokens") or 4000

        try:
            max_output = int(max_output)
        except (TypeError, ValueError):
            max_output = 4000

        input_usd = estimated_input_tokens * input_rate / 1_000_000
        output_usd = max_output * output_rate / 1_000_000
        return await self.usd_to_sats(input_usd + output_usd)

    async def actual_chat(self, model: str, usage: Dict[str, Any]) -> int:
        """Calculate actual cost from usage data returned by upstream.

        usage should have prompt_tokens and completion_tokens (OpenAI format).
        """
        rate = self._get_token_rate(model)
        input_rate = rate.get("input", 2.50)
        output_rate = rate.get("output", 10.00)

        prompt_tokens = int(usage.get("prompt_tokens", 0))
        completion_tokens = int(usage.get("completion_tokens", 0))

        input_usd = prompt_tokens * input_rate / 1_000_000
        output_usd = completion_tokens * output_rate / 1_000_000
        return await self.usd_to_sats(input_usd + output_usd)

    # ── Image generation / editing ─────────────────────────────────

    async def price_image(self, model: str, body: Dict[str, Any]) -> int:
        """Deterministic price for image generation/editing. Looks up model/quality/size."""
        model_rates = self._image_rates.get(model)
        if model_rates is None:
            model_rates = self._image_rates.get("_default", {"_default": {"_default": 0.08}})

        quality = str(body.get("quality", "medium" if "gpt-image" in model else "standard")).lower()
        size = str(body.get("size", "1024x1024")).lower()

        # Navigate: model_rates → quality → size
        quality_rates = model_rates.get(quality)
        if quality_rates is None:
            quality_rates = model_rates.get("_default", {"_default": 0.08})

        usd = quality_rates.get(size)
        if usd is None:
            usd = quality_rates.get("_default", 0.08)

        return await self.usd_to_sats(float(usd))

    # ── Text-to-speech ─────────────────────────────────────────────

    async def price_tts(self, model: str, body: Dict[str, Any]) -> int:
        """Price TTS by character count × per-1M-char rate."""
        rate = self._tts_rates.get(model)
        if rate is None:
            rate = self._tts_rates.get("_default", 15.0)

        text = body.get("input", "")
        char_count = len(str(text))
        usd = char_count * float(rate) / 1_000_000
        return await self.usd_to_sats(usd)

    # ── Audio transcription ────────────────────────────────────────

    async def estimate_audio(self, model: str, raw_bytes: bytes) -> int:
        """Estimate audio transcription cost from file size.

        Heuristic: ~1 minute per MB of audio.
        """
        rate = self._audio_rates.get(model)
        if rate is None:
            rate = self._audio_rates.get("_default", 0.006)

        estimated_minutes = len(raw_bytes) / (1024 * 1024)  # ~1 min/MB
        usd = estimated_minutes * float(rate)
        return await self.usd_to_sats(usd)

    # ── Video generation ───────────────────────────────────────────

    async def price_video(self, model: str, body: Dict[str, Any]) -> int:
        """Price video generation by duration × per-second rate."""
        rate = self._video_rates.get(model)
        if rate is None:
            rate = self._video_rates.get("_default", 0.10)

        duration = body.get("duration", 5)
        try:
            duration = int(duration)
        except (TypeError, ValueError):
            duration = 5

        usd = duration * float(rate)
        return await self.usd_to_sats(usd)

    # ── Embeddings ─────────────────────────────────────────────────

    async def price_embeddings(self, model: str, body: Dict[str, Any]) -> int:
        """Price embeddings by estimated input tokens × per-1M-token rate."""
        rate = self._embedding_rates.get(model)
        if rate is None:
            rate = self._embedding_rates.get("_default", 0.13)

        # Estimate input tokens from the input field
        input_data = body.get("input", "")
        if isinstance(input_data, list):
            # Could be list of strings or list of token arrays
            total_chars = sum(len(str(item)) for item in input_data)
        else:
            total_chars = len(str(input_data))

        estimated_tokens = total_chars / 4.0  # ~4 chars per token
        usd = estimated_tokens * float(rate) / 1_000_000
        return await self.usd_to_sats(usd)

    # ── Flat-rate endpoints ────────────────────────────────────────

    def price_flat(self, endpoint_key: str) -> int:
        """Direct sats lookup for flat-rate endpoints (already includes markup)."""
        return int(self._flat_rates.get(endpoint_key, self._minimum_sats))

    # ── Dispatch: estimate by price_type ───────────────────────────

    async def estimate(
        self,
        price_type: str,
        model: str,
        body: Dict[str, Any],
        raw_bytes: bytes,
    ) -> int:
        """Dispatch to the appropriate pricing method based on price_type."""
        if price_type == "token_usage":
            return await self.estimate_chat(model, body, raw_bytes)
        elif price_type == "image_generation":
            return await self.price_image(model, body)
        elif price_type == "tts":
            return await self.price_tts(model, body)
        elif price_type == "audio_transcription":
            return await self.estimate_audio(model, raw_bytes)
        elif price_type == "video_generation":
            return await self.price_video(model, body)
        elif price_type == "embedding":
            return await self.price_embeddings(model, body)
        elif price_type == "flat":
            return self.price_flat(model)  # model is really endpoint_key here
        else:
            return self._minimum_sats

    # ── Actual cost (post-settlement) ──────────────────────────────

    async def actual_cost(
        self,
        price_type: str,
        model: str,
        usage: Dict[str, Any],
    ) -> int:
        """Calculate actual cost from usage data for post-settlement.

        Only token_usage supports actual calculation; others are deterministic.
        """
        if price_type == "token_usage":
            return await self.actual_chat(model, usage)
        # For deterministic pricing types, actual == estimate
        # This shouldn't normally be called for non-token types
        return self._minimum_sats
