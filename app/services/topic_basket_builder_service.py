"""Auto-discovers candidate wallets from topic markets and manages basket membership."""
from __future__ import annotations

import json
import logging
from collections import Counter
from datetime import timedelta

from sqlalchemy import select, func

from app.config.settings import get_settings
from app.db.engine import get_db
from app.db.models import BasketMembership, Market, Wallet, WalletMetric, WalletTrade
from app.providers.data_api_client import DataApiClient
from app.services.bot_filter_service import BotFilterService
from app.services.cluster_detection_service import ClusterDetectionService
from app.services.market_discovery_service import MarketDiscoveryService
from app.services.wallet_registry_service import WalletRegistryService
from app.services.wallet_scoring_service import WalletScoringService
from app.utils.time_utils import utcnow, days_ago

logger = logging.getLogger(__name__)


class TopicBasketBuilderService:
    """
    Discovers candidate wallets from topic-relevant Polymarket markets,
    evaluates them through age/activity/bot/cluster/performance gates,
    and maintains accepted topic baskets automatically.
    """

    def __init__(self):
        self._data_api = DataApiClient()
        self._registry = WalletRegistryService()
        self._scoring = WalletScoringService()
        self._bot_svc = BotFilterService()
        self._cluster_svc = ClusterDetectionService()

    # ------------------------------------------------------------------ #
    # Main entry point: discover + evaluate for one topic
    # ------------------------------------------------------------------ #

    async def build_topic_basket(self, topic: str) -> dict:
        """
        Full basket-building cycle for a single topic:
        1. Pick active markets for the topic
        2. Discover participant wallets from those markets
        3. Evaluate candidates through acceptance gates
        4. Prune to fit max basket size
        Returns a summary dict for logging.
        """
        settings = get_settings()
        summary = {"topic": topic, "markets_scanned": 0, "candidates_discovered": 0,
                    "accepted": 0, "rejected": 0, "rejection_reasons": Counter()}

        markets = MarketDiscoveryService.get_active_markets(topic=topic)
        markets = markets[:settings.candidate_markets_per_topic]
        summary["markets_scanned"] = len(markets)

        for market in markets:
            try:
                discovered = await self._discover_from_market(market, topic, settings)
                summary["candidates_discovered"] += discovered
            except Exception as exc:
                logger.warning("Discovery failed for market %d (%s): %s", market.id, market.title[:30], exc)

        self._evaluate_candidates(topic, settings, summary)

        logger.info(
            "BASKET BUILD [%s]: scanned %d markets, discovered %d candidates, "
            "accepted %d, rejected %d. Top reasons: %s",
            topic, summary["markets_scanned"], summary["candidates_discovered"],
            summary["accepted"], summary["rejected"],
            dict(summary["rejection_reasons"].most_common(5)),
        )
        return summary

    async def build_all_topics(self) -> list[dict]:
        """Run basket building for all watched topics."""
        settings = get_settings()
        results = []
        for topic in settings.topic_list:
            try:
                result = await self.build_topic_basket(topic)
                results.append(result)
            except Exception as exc:
                logger.error("Basket build failed for topic '%s': %s", topic, exc)
        return results

    # ------------------------------------------------------------------ #
    # Step 1: Discover participants from a market
    # ------------------------------------------------------------------ #

    async def _discover_from_market(self, market: Market, topic: str, settings) -> int:
        """Fetch participants for a market and upsert them as candidates."""
        if not market.condition_id:
            return 0

        participants = await self._data_api.fetch_market_participants(
            market.condition_id, max_wallets=settings.candidate_wallets_per_market,
        )

        discovered = 0
        for p in participants:
            addr = (p.get("user") or "").strip()
            if not addr or len(addr) < 10:
                continue
            wallet_id = self._registry.upsert_discovered_wallet(
                wallet_address=addr, topic=topic, source_market_id=market.id,
            )
            if wallet_id:
                discovered += 1

        return discovered

    # ------------------------------------------------------------------ #
    # Step 2: Evaluate all candidates for a topic
    # ------------------------------------------------------------------ #

    def _evaluate_candidates(self, topic: str, settings, summary: dict) -> None:
        """Run acceptance gates on all candidate memberships for a topic."""
        with get_db() as session:
            candidates = session.execute(
                select(BasketMembership).where(
                    BasketMembership.topic == topic,
                    BasketMembership.status == "candidate",
                )
            ).scalars().all()

            for mbr in candidates:
                wallet = session.get(Wallet, mbr.wallet_id)
                if not wallet:
                    continue

                ok, reason = self._run_gates(session, wallet, topic, settings)
                mbr.evaluated_at = utcnow()

                if ok:
                    metric = session.execute(
                        select(WalletMetric).where(WalletMetric.wallet_id == wallet.id)
                        .order_by(WalletMetric.calculated_at.desc()).limit(1)
                    ).scalar_one_or_none()
                    mbr.membership_score = metric.trust_score if metric else None
                    mbr.status = "accepted"
                    mbr.accepted_at = utcnow()
                    mbr.rejection_reason = None
                    summary["accepted"] += 1
                else:
                    mbr.status = "rejected"
                    mbr.rejected_at = utcnow()
                    mbr.rejection_reason = reason
                    summary["rejected"] += 1
                    summary["rejection_reasons"][reason] += 1

        self._enforce_cluster_limit(topic, settings)
        self._enforce_basket_size(topic, settings)

    def _run_gates(self, session, wallet: Wallet, topic: str, settings) -> tuple[bool, str]:
        """
        Sequential evaluation gates.  Returns (passed, rejection_reason).
        """
        # A. Age gate
        age = days_ago(wallet.first_trade_at or wallet.first_seen_at)
        if age is None or age < settings.min_wallet_age_days:
            return False, f"age_too_young ({age:.0f}d < {settings.min_wallet_age_days}d)" if age else "age_unknown"

        # B. Activity gate
        trade_count = session.execute(
            select(func.count(WalletTrade.id)).where(WalletTrade.wallet_id == wallet.id)
        ).scalar() or 0
        if trade_count < settings.min_wallet_trade_count:
            return False, f"insufficient_trades ({trade_count} < {settings.min_wallet_trade_count})"

        # C. Bot gate
        is_bot, reasons = self._bot_svc.scan_wallet(wallet)
        if is_bot:
            if not wallet.is_bot_suspect:
                with get_db() as s2:
                    w2 = s2.get(Wallet, wallet.id)
                    if w2:
                        w2.is_bot_suspect = True
            return False, f"bot_suspect ({'; '.join(reasons)})"

        # D. Performance gate (if resolved history required)
        if settings.require_resolved_history_for_acceptance:
            metric = session.execute(
                select(WalletMetric).where(WalletMetric.wallet_id == wallet.id)
                .order_by(WalletMetric.calculated_at.desc()).limit(1)
            ).scalar_one_or_none()
            if not metric or metric.win_proxy_30d is None:
                return False, "no_resolved_history"

        return True, ""

    # ------------------------------------------------------------------ #
    # Cluster-aware pruning: keep only best representative per cluster
    # ------------------------------------------------------------------ #

    def _enforce_cluster_limit(self, topic: str, settings) -> None:
        """If cluster_one_wallet_per_topic, keep only the highest-scoring member per cluster."""
        if not settings.cluster_one_wallet_per_topic:
            return

        with get_db() as session:
            accepted = session.execute(
                select(BasketMembership).where(
                    BasketMembership.topic == topic,
                    BasketMembership.status == "accepted",
                )
            ).scalars().all()

            cluster_groups: dict[str, list[BasketMembership]] = {}
            for m in accepted:
                wallet = session.get(Wallet, m.wallet_id)
                if wallet and wallet.cluster_id:
                    cluster_groups.setdefault(wallet.cluster_id, []).append(m)

            for cid, members in cluster_groups.items():
                members.sort(key=lambda m: m.membership_score or 0, reverse=True)
                best = members[0]
                best.independent_cluster_key = cid
                for dup in members[1:]:
                    dup.status = "rejected"
                    dup.rejected_at = utcnow()
                    dup.rejection_reason = f"cluster_duplicate ({cid}), kept wallet {best.wallet_id}"

    # ------------------------------------------------------------------ #
    # Max basket size enforcement
    # ------------------------------------------------------------------ #

    def _enforce_basket_size(self, topic: str, settings) -> None:
        """Keep only the top N wallets by membership_score."""
        max_size = settings.basket_max_wallets_per_topic
        with get_db() as session:
            accepted = session.execute(
                select(BasketMembership).where(
                    BasketMembership.topic == topic,
                    BasketMembership.status.in_(["accepted", "manual"]),
                ).order_by(BasketMembership.membership_score.desc())
            ).scalars().all()

            if len(accepted) > max_size:
                for overflow in accepted[max_size:]:
                    if overflow.source != "manual":
                        overflow.status = "rejected"
                        overflow.rejected_at = utcnow()
                        overflow.rejection_reason = "basket_size_overflow"

    # ------------------------------------------------------------------ #
    # Stats for logging/UI
    # ------------------------------------------------------------------ #

    @staticmethod
    def get_basket_summary(topic: str) -> dict:
        """Return counts of basket membership statuses for a topic."""
        with get_db() as session:
            rows = session.execute(
                select(BasketMembership.status, func.count(BasketMembership.id))
                .where(BasketMembership.topic == topic)
                .group_by(BasketMembership.status)
            ).all()
            return {status: count for status, count in rows}
