"""Client for Polymarket CLOB API - order book and price data."""
from __future__ import annotations

import logging
from typing import Any

import httpx

from app.utils.retry import async_retry

logger = logging.getLogger(__name__)

CLOB_BASE_URL = "https://clob.polymarket.com"


class ClobClient:
    """Read-only CLOB client for order book data."""

    def __init__(self, timeout: float = 15.0):
        self._timeout = timeout

    async def fetch_order_book(self, token_id: str) -> dict[str, Any]:
        """Fetch the current order book for a token."""
        url = f"{CLOB_BASE_URL}/book"
        params = {"token_id": token_id}

        async def _do_request():
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.get(url, params=params)
                resp.raise_for_status()
                return resp.json()

        try:
            return await async_retry(_do_request, max_attempts=3, base_delay=1.0)
        except Exception as exc:
            logger.error("CLOB order book fetch failed for %s: %s", token_id, exc)
            return {}

    async def fetch_price(self, token_id: str) -> dict[str, Any]:
        """Fetch the current price info for a token."""
        url = f"{CLOB_BASE_URL}/price"
        params = {"token_id": token_id}

        async def _do_request():
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.get(url, params=params)
                resp.raise_for_status()
                return resp.json()

        try:
            return await async_retry(_do_request, max_attempts=2, base_delay=1.0)
        except Exception as exc:
            logger.warning("CLOB price fetch failed for %s: %s", token_id, exc)
            return {}

    async def fetch_midpoint(self, token_id: str) -> float | None:
        """Fetch the current midpoint for a token."""
        url = f"{CLOB_BASE_URL}/midpoint"
        params = {"token_id": token_id}

        async def _do_request():
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.get(url, params=params)
                resp.raise_for_status()
                return resp.json()

        try:
            data = await async_retry(_do_request, max_attempts=2, base_delay=1.0)
            mid = data.get("mid")
            return float(mid) if mid is not None else None
        except Exception as exc:
            logger.warning("CLOB midpoint fetch failed for %s: %s", token_id, exc)
            return None

    def parse_book(self, book: dict[str, Any]) -> dict[str, float | None]:
        """Parse order book into best bid/ask."""
        bids = book.get("bids", [])
        asks = book.get("asks", [])
        best_bid = float(bids[0]["price"]) if bids else None
        best_ask = float(asks[0]["price"]) if asks else None
        spread = (best_ask - best_bid) if (best_bid is not None and best_ask is not None) else None
        mid = ((best_bid + best_ask) / 2) if spread is not None else None
        return {"best_bid": best_bid, "best_ask": best_ask, "spread": spread, "mid": mid}
