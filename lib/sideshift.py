from __future__ import annotations

import time
import logging
from typing import Any, Dict, List, Optional

import httpx


logger = logging.getLogger("sideshift")


class SideShiftError(Exception):
    def __init__(
        self,
        message: str,
        *,
        status_code: Optional[int] = None,
        provider_code: Optional[str] = None,
        provider_message: Optional[str] = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.provider_code = provider_code
        self.provider_message = provider_message


class SideShiftClient:
    BASE_URL = "https://sideshift.ai/api/v2"

    def __init__(self, affiliate_id: str, private_key: str) -> None:
        self.affiliate_id = affiliate_id
        self.private_key = private_key
        self._coins_cache: Optional[List[Dict[str, Any]]] = None
        self._coins_cached_at: float = 0.0

    async def get_pair(
        self, deposit_coin: str, deposit_network: str
    ) -> Dict[str, Any]:
        """Get min/max/rate for a deposit→BTC-Lightning pair."""
        pair = f"{deposit_coin}-{deposit_network}/BTC-lightning"
        return await self._request("GET", f"/pair/{pair}")

    async def create_fixed_shift(
        self,
        deposit_coin: str,
        deposit_network: str,
        settle_address: str,
        settle_amount_btc: str,
        refund_address: Optional[str] = None,
        user_ip: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Create a fixed-rate shift.

        SideShift v2 expects a quote-first flow:
        1) POST /quotes to obtain quote id
        2) POST /shifts/fixed with quoteId + settleAddress
        """
        quote_body: Dict[str, Any] = {
            "depositCoin": deposit_coin,
            "depositNetwork": deposit_network,
            "settleCoin": "BTC",
            "settleNetwork": "lightning",
            "settleAmount": settle_amount_btc,
            "affiliateId": self.affiliate_id,
        }
        quote = await self._request("POST", "/quotes", json_body=quote_body, user_ip=user_ip)
        quote_id = quote.get("id")
        if not quote_id:
            raise SideShiftError("sideshift quote response missing id")

        body: Dict[str, Any] = {
            "quoteId": quote_id,
            "settleAddress": settle_address,
            "affiliateId": self.affiliate_id,
        }
        if refund_address:
            body["refundAddress"] = refund_address
        return await self._request("POST", "/shifts/fixed", json_body=body, user_ip=user_ip)

    async def get_shift(self, shift_id: str) -> Dict[str, Any]:
        """Get current status of a shift."""
        return await self._request("GET", f"/shifts/{shift_id}")

    async def list_coins(self) -> List[Dict[str, Any]]:
        """List all supported coins. Cached for 1 hour."""
        now = time.time()
        if self._coins_cache is not None and now - self._coins_cached_at < 3600:
            return self._coins_cache
        result = await self._request("GET", "/coins")
        if isinstance(result, list):
            self._coins_cache = result
            self._coins_cached_at = now
        return self._coins_cache or []

    async def _request(
        self,
        method: str,
        path: str,
        json_body: Optional[Dict[str, Any]] = None,
        user_ip: Optional[str] = None,
    ) -> Any:
        url = f"{self.BASE_URL}{path}"
        headers = {"x-sideshift-secret": self.private_key}
        if user_ip:
            headers["x-user-ip"] = user_ip
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.request(
                    method, url, headers=headers, json=json_body
                )
        except httpx.HTTPError as exc:
            logger.warning("sideshift_request_failed method=%s path=%s error=%s", method, path, exc)
            raise SideShiftError(f"sideshift request failed: {exc}") from exc

        if response.status_code >= 400:
            provider_code: Optional[str] = None
            provider_message: Optional[str] = None
            try:
                parsed = response.json()
                if isinstance(parsed, dict):
                    error_payload = parsed.get("error")
                    if isinstance(error_payload, dict):
                        raw_code = error_payload.get("code")
                        raw_message = error_payload.get("message")
                        if isinstance(raw_code, str) and raw_code.strip():
                            provider_code = raw_code.strip()
                        if isinstance(raw_message, str) and raw_message.strip():
                            provider_message = raw_message.strip()
            except ValueError:
                parsed = None

            excerpt = response.text[:300].strip() or None
            message = provider_message or excerpt or "unknown sideshift error"
            logger.warning(
                "sideshift_http_error method=%s path=%s status=%s code=%s",
                method,
                path,
                response.status_code,
                provider_code or "-",
            )
            raise SideShiftError(
                f"sideshift returned {response.status_code}: {message}",
                status_code=response.status_code,
                provider_code=provider_code,
                provider_message=provider_message or excerpt,
            )

        try:
            return response.json()
        except ValueError as exc:
            raise SideShiftError("sideshift returned non-json response") from exc
