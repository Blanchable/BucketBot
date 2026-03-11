"""Client for Polymarket Data API - wallet trade history, profiles, and market participants."""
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

    # ------------------------------------------------------------------ #
    # Market-participant discovery (public trades endpoint)
    # ------------------------------------------------------------------ #

    async def fetch_market_trades(
        self,
        condition_id: str,
        limit: int = 500,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """
        Fetch recent trades on a market by condition_id.
        Uses the public data-api /trades endpoint with market filter.
        Returns normalised trade dicts with at minimum:
          user, side, outcome, price, size, timestamp, condition_id
        """
        url = f"{DATA_API_BASE}/trades"
        params: dict[str, Any] = {"market": condition_id, "limit": limit, "offset": offset}

        async def _do_request():
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.get(url, params=params)
                resp.raise_for_status()
                return resp.json()

        try:
            raw = await async_retry(_do_request, max_attempts=3, base_delay=2.0)
        except Exception as exc:
            logger.warning("Market trades fetch failed for %s: %s", condition_id, exc)
            return []

        return self._normalize_market_trades(raw, condition_id)

    async def fetch_market_participants(
        self,
        condition_id: str,
        max_wallets: int = 30,
    ) -> list[dict[str, Any]]:
        """
        Discover unique wallet addresses that recently traded a market.
        Returns a list of dicts: {address, side, outcome, price, size, timestamp}.
        Deduplicates to unique addresses, keeping the most recent trade per address.
        """
        trades = await self.fetch_market_trades(condition_id, limit=min(max_wallets * 5, 1000))
        if not trades:
            return []

        best_per_addr: dict[str, dict[str, Any]] = {}
        for t in trades:
            addr = (t.get("user") or "").lower().strip()
            if not addr:
                continue
            existing = best_per_addr.get(addr)
            if existing is None or (t.get("timestamp") or "") > (existing.get("timestamp") or ""):
                best_per_addr[addr] = t

        participants = sorted(best_per_addr.values(), key=lambda x: x.get("timestamp") or "", reverse=True)
        return participants[:max_wallets]

    @staticmethod
    def _normalize_market_trades(raw: Any, condition_id: str) -> list[dict[str, Any]]:
        """
        Normalise the response from /trades into a stable shape.
        The endpoint may return a list of trade dicts or a wrapper object.
        """
        items: list[dict[str, Any]] = []
        if isinstance(raw, list):
            items = raw
        elif isinstance(raw, dict):
            items = raw.get("data") or raw.get("trades") or raw.get("history") or []

        normalised: list[dict[str, Any]] = []
        for t in items:
            if not isinstance(t, dict):
                continue
            user = (
                t.get("maker_address")
                or t.get("taker_address")
                or t.get("user")
                or t.get("owner")
                or t.get("proxyWallet")
                or ""
            )
            side = t.get("side") or t.get("type") or "unknown"
            outcome = t.get("outcome") or t.get("asset") or None
            price = None
            try:
                price = float(t.get("price", 0))
            except (ValueError, TypeError):
                pass
            size = None
            try:
                size = float(t.get("size") or t.get("amount", 0))
            except (ValueError, TypeError):
                pass
            ts = t.get("timestamp") or t.get("createdAt") or t.get("matchTime") or None

            normalised.append({
                "user": user,
                "side": side,
                "outcome": outcome,
                "price": price,
                "size": size,
                "timestamp": ts,
                "condition_id": condition_id,
                "raw": t,
            })

        return normalised
