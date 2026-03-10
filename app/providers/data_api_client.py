"""Client for Polymarket Data API - wallet trade history and profiles."""
from __future__ import annotations

import logging
from typing import Any

import httpx

from app.utils.retry import async_retry

logger = logging.getLogger(__name__)

DATA_API_BASE = "https://data-api.polymarket.com"


class DataApiClient:
    """Fetch wallet activity data from the public Polymarket Data API."""

    def __init__(self, timeout: float = 30.0):
        self._timeout = timeout

    async def fetch_wallet_trades(
        self,
        wallet_address: str,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """Fetch trade history for a specific wallet."""
        params = {"limit": limit, "offset": offset}
        url = f"{DATA_API_BASE}/activity/{wallet_address}"

        async def _do_request():
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.get(url, params=params)
                resp.raise_for_status()
                data = resp.json()
                if isinstance(data, dict) and "history" in data:
                    return data["history"]
                if isinstance(data, list):
                    return data
                return []

        try:
            return await async_retry(_do_request, max_attempts=3, base_delay=2.0)
        except Exception as exc:
            logger.error("Data API trade fetch failed for %s: %s", wallet_address, exc)
            return []

    async def fetch_wallet_all_trades(
        self,
        wallet_address: str,
        max_pages: int = 5,
    ) -> list[dict[str, Any]]:
        """Page through all trades for a wallet."""
        all_trades: list[dict[str, Any]] = []
        for page in range(max_pages):
            batch = await self.fetch_wallet_trades(wallet_address, limit=100, offset=page * 100)
            if not batch:
                break
            all_trades.extend(batch)
            if len(batch) < 100:
                break
        return all_trades

    async def fetch_wallet_profile(self, wallet_address: str) -> dict[str, Any]:
        """Fetch wallet profile/summary info."""
        url = f"{DATA_API_BASE}/profile/{wallet_address}"

        async def _do_request():
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.get(url)
                resp.raise_for_status()
                return resp.json()

        try:
            return await async_retry(_do_request, max_attempts=3, base_delay=2.0)
        except Exception as exc:
            logger.warning("Data API profile fetch failed for %s: %s", wallet_address, exc)
            return {}
