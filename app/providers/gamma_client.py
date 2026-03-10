"""Client for Polymarket Gamma API - market discovery."""
from __future__ import annotations

import json
import logging
from typing import Any

import httpx

from app.utils.retry import async_retry

logger = logging.getLogger(__name__)

GAMMA_BASE_URL = "https://gamma-api.polymarket.com"


class GammaClient:
    """Fetch active markets and events from the Gamma API."""

    def __init__(self, timeout: float = 30.0):
        self._timeout = timeout

    async def fetch_markets(
        self,
        active: bool = True,
        closed: bool = False,
        limit: int = 100,
        offset: int = 0,
        tag: str | None = None,
    ) -> list[dict[str, Any]]:
        """Fetch markets from Gamma with optional tag filter."""
        params: dict[str, Any] = {
            "limit": limit,
            "offset": offset,
            "active": str(active).lower(),
            "closed": str(closed).lower(),
        }
        if tag:
            params["tag"] = tag

        async def _do_request():
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.get(f"{GAMMA_BASE_URL}/markets", params=params)
                resp.raise_for_status()
                return resp.json()

        try:
            data = await async_retry(_do_request, max_attempts=3, base_delay=2.0)
            if isinstance(data, list):
                return data
            return data if isinstance(data, list) else []
        except Exception as exc:
            logger.error("Gamma market fetch failed: %s", exc)
            return []

    async def fetch_all_active_markets(self, tag: str | None = None, max_pages: int = 10) -> list[dict[str, Any]]:
        """Page through all active markets."""
        all_markets: list[dict[str, Any]] = []
        for page in range(max_pages):
            batch = await self.fetch_markets(active=True, closed=False, limit=100, offset=page * 100, tag=tag)
            if not batch:
                break
            all_markets.extend(batch)
            if len(batch) < 100:
                break
        logger.info("Gamma: fetched %d active markets (tag=%s)", len(all_markets), tag)
        return all_markets

    async def fetch_events(self, limit: int = 50, offset: int = 0) -> list[dict[str, Any]]:
        params = {"limit": limit, "offset": offset, "active": "true"}

        async def _do_request():
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.get(f"{GAMMA_BASE_URL}/events", params=params)
                resp.raise_for_status()
                return resp.json()

        try:
            return await async_retry(_do_request, max_attempts=3, base_delay=2.0)
        except Exception as exc:
            logger.error("Gamma event fetch failed: %s", exc)
            return []
