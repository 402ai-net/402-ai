from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

import httpx


class SideShiftError(Exception):
    pass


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
    ) -> Dict[str, Any]:
        """Create a fixed-rate shift. SideShift locks the rate for ~15min."""
        body: Dict[str, Any] = {
            "settleMethodId": "BTC-lightning",
            "depositMethodId": f"{deposit_coin}-{deposit_network}",
            "settleAddress": settle_address,
            "settleAmount": settle_amount_btc,
            "affiliateId": self.affiliate_id,
        }
        if refund_address:
            body["refundAddress"] = refund_address
        return await self._request("POST", "/shifts/fixed", json_body=body)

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
    ) -> Any:
        url = f"{self.BASE_URL}{path}"
        headers = {"x-sideshift-secret": self.private_key}
        try:
            async with httpx.AsyncClient(timeout=30) as client:
                response = await client.request(
                    method, url, headers=headers, json=json_body
                )
        except httpx.HTTPError as exc:
            raise SideShiftError(f"sideshift request failed: {exc}") from exc

        if response.status_code >= 400:
            raise SideShiftError(
                f"sideshift returned {response.status_code}: {response.text[:300]}"
            )

        try:
            return response.json()
        except ValueError as exc:
            raise SideShiftError("sideshift returned non-json response") from exc
