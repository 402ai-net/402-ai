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

    async def sats_to_usd(self, sats: int) -> float:
        """Convert sats to USD at current BTC/USD."""
        if sats <= 0:
            return 0.0
        btc_usd = await self._btc_usd()
        return (float(sats) * float(btc_usd)) / 100_000_000.0

    @staticmethod
    def usd_to_micros(usd: float) -> int:
        return max(0, int(round(float(usd) * 1_000_000)))

    # ── Token rate lookup ──────────────────────────────────────────

    def _get_token_rate(self, model: str) -> Dict[str, float]:
        rate = self._token_rates.get(model)
        if rate is None:
            rate = self._token_rates.get("_default", {"input": 2.50, "output": 10.00})
        return rate

    # ── Chat / Responses (token-based) ─────────────────────────────

    async def estimate_chat_usd(self, model: str, body: Dict[str, Any], raw_bytes: bytes) -> float:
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
        return float(input_usd + output_usd)

    async def estimate_chat(self, model: str, body: Dict[str, Any], raw_bytes: bytes) -> int:
        usd = await self.estimate_chat_usd(model, body, raw_bytes)
        return await self.usd_to_sats(usd)

    async def actual_chat_usd(self, model: str, usage: Dict[str, Any]) -> float:
        """Calculate actual cost from usage data returned by upstream.

        Supports both chat-style usage (`prompt_tokens`, `completion_tokens`)
        and responses-style usage (`input_tokens`, `output_tokens`).
        """
        rate = self._get_token_rate(model)
        input_rate = rate.get("input", 2.50)
        output_rate = rate.get("output", 10.00)

        prompt_tokens = int(usage.get("prompt_tokens", usage.get("input_tokens", 0)) or 0)
        completion_tokens = int(usage.get("completion_tokens", usage.get("output_tokens", 0)) or 0)

        input_usd = prompt_tokens * input_rate / 1_000_000
        output_usd = completion_tokens * output_rate / 1_000_000
        return float(input_usd + output_usd)

    async def actual_chat(self, model: str, usage: Dict[str, Any]) -> int:
        usd = await self.actual_chat_usd(model, usage)
        return await self.usd_to_sats(usd)

    # ── Image generation / editing ─────────────────────────────────

    async def price_image_usd(self, model: str, body: Dict[str, Any]) -> float:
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

        return float(usd)

    async def price_image(self, model: str, body: Dict[str, Any]) -> int:
        usd = await self.price_image_usd(model, body)
        return await self.usd_to_sats(usd)

    # ── Text-to-speech ─────────────────────────────────────────────

    async def price_tts_usd(self, model: str, body: Dict[str, Any]) -> float:
        """Price TTS by character count × per-1M-char rate."""
        rate = self._tts_rates.get(model)
        if rate is None:
            rate = self._tts_rates.get("_default", 15.0)

        text = body.get("input", "")
        char_count = len(str(text))
        usd = char_count * float(rate) / 1_000_000
        return float(usd)

    async def price_tts(self, model: str, body: Dict[str, Any]) -> int:
        usd = await self.price_tts_usd(model, body)
        return await self.usd_to_sats(usd)

    # ── Audio transcription ────────────────────────────────────────

    async def estimate_audio_usd(self, model: str, raw_bytes: bytes) -> float:
        """Estimate audio transcription cost from file size.

        Heuristic: ~1 minute per MB of audio.
        """
        rate = self._audio_rates.get(model)
        if rate is None:
            rate = self._audio_rates.get("_default", 0.006)

        estimated_minutes = len(raw_bytes) / (1024 * 1024)  # ~1 min/MB
        usd = estimated_minutes * float(rate)
        return float(usd)

    async def estimate_audio(self, model: str, raw_bytes: bytes) -> int:
        usd = await self.estimate_audio_usd(model, raw_bytes)
        return await self.usd_to_sats(usd)

    # ── Video generation ───────────────────────────────────────────

    async def price_video_usd(self, model: str, body: Dict[str, Any]) -> float:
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
        return float(usd)

    async def price_video(self, model: str, body: Dict[str, Any]) -> int:
        usd = await self.price_video_usd(model, body)
        return await self.usd_to_sats(usd)

    # ── Embeddings ─────────────────────────────────────────────────

    async def price_embeddings_usd(self, model: str, body: Dict[str, Any]) -> float:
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
        return float(usd)

    async def price_embeddings(self, model: str, body: Dict[str, Any]) -> int:
        usd = await self.price_embeddings_usd(model, body)
        return await self.usd_to_sats(usd)

    # ── Flat-rate endpoints ────────────────────────────────────────

    def price_flat(self, endpoint_key: str) -> int:
        """Direct sats lookup for flat-rate endpoints (already includes markup)."""
        return int(self._flat_rates.get(endpoint_key, self._minimum_sats))

    async def price_flat_usd(self, endpoint_key: str) -> float:
        sats = self.price_flat(endpoint_key)
        return await self.sats_to_usd(sats)

    async def estimate_usd(
        self,
        price_type: str,
        model: str,
        body: Dict[str, Any],
        raw_bytes: bytes,
    ) -> float:
        if price_type == "token_usage":
            return await self.estimate_chat_usd(model, body, raw_bytes)
        elif price_type == "image_generation":
            return await self.price_image_usd(model, body)
        elif price_type == "tts":
            return await self.price_tts_usd(model, body)
        elif price_type == "audio_transcription":
            return await self.estimate_audio_usd(model, raw_bytes)
        elif price_type == "video_generation":
            return await self.price_video_usd(model, body)
        elif price_type == "embedding":
            return await self.price_embeddings_usd(model, body)
        elif price_type == "flat":
            return await self.price_flat_usd(model)  # model is really endpoint_key here
        return 0.0

    # ── Dispatch: estimate by price_type ───────────────────────────

    async def estimate(
        self,
        price_type: str,
        model: str,
        body: Dict[str, Any],
        raw_bytes: bytes,
    ) -> int:
        """Dispatch to the appropriate pricing method based on price_type."""
        if price_type == "flat":
            return self.price_flat(model)  # model is really endpoint_key here
        usd = await self.estimate_usd(price_type, model, body, raw_bytes)
        return await self.usd_to_sats(usd)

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

    async def actual_cost_usd(
        self,
        price_type: str,
        model: str,
        usage: Dict[str, Any],
    ) -> float:
        if price_type == "token_usage":
            return await self.actual_chat_usd(model, usage)
        return 0.0
