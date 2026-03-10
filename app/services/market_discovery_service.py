"""Service for discovering and tracking Polymarket markets by topic."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config.settings import get_settings
from app.db.engine import get_db
from app.db.models import Market
from app.providers.gamma_client import GammaClient
from app.utils.time_utils import utcnow, parse_iso

logger = logging.getLogger(__name__)

TOPIC_KEYWORDS: dict[str, list[str]] = {
    "politics": ["election", "president", "congress", "senate", "governor", "political", "vote", "democrat", "republican", "biden", "trump", "party"],
    "geopolitics": ["war", "conflict", "nato", "china", "russia", "ukraine", "sanctions", "military", "treaty", "invasion"],
    "macro": ["inflation", "fed", "interest rate", "gdp", "recession", "unemployment", "cpi", "fomc", "treasury", "economy"],
    "crypto": ["bitcoin", "ethereum", "btc", "eth", "crypto", "token", "blockchain", "defi", "solana", "coinbase"],
    "sports": ["nba", "nfl", "mlb", "nhl", "soccer", "football", "basketball", "baseball", "championship", "super bowl", "world cup", "ufc", "tennis"],
}


class MarketDiscoveryService:
    """Discovers and classifies Polymarket markets by topic."""

    def __init__(self):
        self._gamma = GammaClient()

    def classify_topic(self, market_data: dict[str, Any]) -> str:
        """Classify a market into a topic based on tags and title keywords."""
        title = (market_data.get("question") or market_data.get("title") or "").lower()
        slug = (market_data.get("market_slug") or market_data.get("slug") or "").lower()
        event_slug = (market_data.get("event_slug") or "").lower()
        tags_raw = market_data.get("tags") or []
        if isinstance(tags_raw, str):
            tags_raw = [t.strip().lower() for t in tags_raw.split(",")]
        tags = [t.lower() if isinstance(t, str) else "" for t in tags_raw]

        combined = f"{title} {slug} {event_slug} {' '.join(tags)}"

        for topic, keywords in TOPIC_KEYWORDS.items():
            for kw in keywords:
                if kw in combined:
                    return topic

        return "custom"

    async def discover_markets(self, topics: list[str] | None = None) -> int:
        """Fetch active markets and store/update them in DB."""
        settings = get_settings()
        topics = topics or settings.topic_list

        raw_markets = await self._gamma.fetch_all_active_markets()
        stored = 0

        with get_db() as session:
            for mkt in raw_markets:
                condition_id = mkt.get("condition_id") or mkt.get("conditionId")
                if not condition_id:
                    continue

                topic = self.classify_topic(mkt)
                if topic not in topics and "custom" not in topics:
                    continue

                title = mkt.get("question") or mkt.get("title") or "Unknown"

                tokens = mkt.get("tokens") or []
                yes_token = None
                no_token = None
                for tok in tokens:
                    outcome = (tok.get("outcome") or "").lower()
                    if outcome == "yes":
                        yes_token = tok.get("token_id")
                    elif outcome == "no":
                        no_token = tok.get("token_id")

                end_date = parse_iso(mkt.get("end_date_iso") or mkt.get("endDate"))

                existing = session.execute(
                    select(Market).where(Market.condition_id == condition_id)
                ).scalar_one_or_none()

                if existing:
                    existing.title = title
                    existing.topic = topic
                    existing.active = mkt.get("active", True)
                    existing.closed = mkt.get("closed", False)
                    existing.last_seen_at = utcnow()
                    if yes_token:
                        existing.yes_token_id = yes_token
                    if no_token:
                        existing.no_token_id = no_token
                    if end_date:
                        existing.end_date = end_date
                    existing.metadata_json = json.dumps(mkt, default=str)[:4096]
                else:
                    new_market = Market(
                        condition_id=condition_id,
                        market_slug=mkt.get("market_slug") or mkt.get("slug"),
                        event_slug=mkt.get("event_slug"),
                        title=title,
                        topic=topic,
                        active=mkt.get("active", True),
                        closed=mkt.get("closed", False),
                        yes_token_id=yes_token,
                        no_token_id=no_token,
                        end_date=end_date,
                        last_seen_at=utcnow(),
                        metadata_json=json.dumps(mkt, default=str)[:4096],
                    )
                    session.add(new_market)
                    stored += 1

        logger.info("Market discovery complete: %d new markets stored, %d total processed", stored, len(raw_markets))
        return stored

    @staticmethod
    def get_active_markets(topic: str | None = None) -> list[Market]:
        """Get active markets from DB, optionally filtered by topic."""
        with get_db() as session:
            q = select(Market).where(Market.active == True)
            if topic:
                q = q.where(Market.topic == topic)
            result = session.execute(q).scalars().all()
            session.expunge_all()
            return list(result)

    @staticmethod
    def get_all_markets() -> list[Market]:
        """Get all markets from DB."""
        with get_db() as session:
            result = session.execute(select(Market).order_by(Market.last_seen_at.desc())).scalars().all()
            session.expunge_all()
            return list(result)
