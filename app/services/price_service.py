"""Service for refreshing market prices from CLOB."""
from __future__ import annotations

import logging

from sqlalchemy import select

from app.db.engine import get_db
from app.db.models import Market, MarketPrice
from app.providers.clob_client import ClobClient
from app.utils.time_utils import utcnow

logger = logging.getLogger(__name__)


class PriceService:
    """Fetches and stores current market prices."""

    def __init__(self):
        self._clob = ClobClient()

    async def refresh_market_prices(self, market: Market) -> None:
        """Fetch current order book and store a price snapshot."""
        if not market.yes_token_id:
            return

        try:
            yes_book = await self._clob.fetch_order_book(market.yes_token_id)
            yes_parsed = self._clob.parse_book(yes_book)

            no_parsed = {"best_bid": None, "best_ask": None, "spread": None, "mid": None}
            if market.no_token_id:
                no_book = await self._clob.fetch_order_book(market.no_token_id)
                no_parsed = self._clob.parse_book(no_book)

            with get_db() as session:
                price = MarketPrice(
                    market_id=market.id,
                    timestamp=utcnow(),
                    best_yes_bid=yes_parsed["best_bid"],
                    best_yes_ask=yes_parsed["best_ask"],
                    best_no_bid=no_parsed["best_bid"],
                    best_no_ask=no_parsed["best_ask"],
                    spread_yes=yes_parsed["spread"],
                    spread_no=no_parsed["spread"],
                    mid_yes=yes_parsed["mid"],
                    mid_no=no_parsed["mid"],
                )
                session.add(price)

        except Exception as exc:
            logger.warning("Price refresh failed for market %s: %s", market.id, exc)

    async def refresh_all_active(self) -> int:
        """Refresh prices for all active markets with token IDs."""
        with get_db() as session:
            markets = session.execute(
                select(Market).where(
                    Market.active == True,
                    Market.yes_token_id.isnot(None),
                )
            ).scalars().all()
            session.expunge_all()

        count = 0
        for m in markets:
            try:
                await self.refresh_market_prices(m)
                count += 1
            except Exception as exc:
                logger.warning("Price refresh failed for %s: %s", m.id, exc)

        logger.debug("Refreshed prices for %d markets", count)
        return count
