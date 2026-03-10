"""Service for computing wallet trust scores and metrics."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, func

from app.config.settings import get_settings
from app.db.engine import get_db
from app.db.models import Wallet, WalletMetric, WalletTrade, Market
from app.utils.time_utils import utcnow

logger = logging.getLogger(__name__)


class WalletScoringService:
    """Computes wallet metrics and trust scores."""

    def compute_metrics(self, wallet: Wallet) -> None:
        """Compute and store metrics for a single wallet."""
        settings = get_settings()
        now = utcnow()
        cutoff_7d = now - timedelta(days=7)
        cutoff_30d = now - timedelta(days=30)

        with get_db() as session:
            total_count = session.execute(
                select(func.count(WalletTrade.id)).where(WalletTrade.wallet_id == wallet.id)
            ).scalar() or 0

            count_30d = session.execute(
                select(func.count(WalletTrade.id)).where(
                    WalletTrade.wallet_id == wallet.id,
                    WalletTrade.timestamp >= cutoff_30d,
                )
            ).scalar() or 0

            count_7d = session.execute(
                select(func.count(WalletTrade.id)).where(
                    WalletTrade.wallet_id == wallet.id,
                    WalletTrade.timestamp >= cutoff_7d,
                )
            ).scalar() or 0

            entry_quality_30d = self._compute_entry_quality(session, wallet.id, cutoff_30d)
            entry_quality_7d = self._compute_entry_quality(session, wallet.id, cutoff_7d)

            win_proxy_30d = self._compute_win_proxy(session, wallet.id, cutoff_30d)
            win_proxy_7d = self._compute_win_proxy(session, wallet.id, cutoff_7d)

            spec_score = self._compute_specialization(session, wallet.id, wallet.basket_topic)

            trust = self._compute_trust_score(
                settings=settings,
                win_proxy_7d=win_proxy_7d,
                win_proxy_30d=win_proxy_30d,
                entry_quality_7d=entry_quality_7d,
                entry_quality_30d=entry_quality_30d,
                specialization=spec_score,
                is_bot=wallet.is_bot_suspect,
                cluster_id=wallet.cluster_id,
            )

            score_details = {
                "win_proxy_7d": win_proxy_7d,
                "win_proxy_30d": win_proxy_30d,
                "entry_quality_7d": entry_quality_7d,
                "entry_quality_30d": entry_quality_30d,
                "specialization": spec_score,
                "is_bot": wallet.is_bot_suspect,
                "cluster_id": wallet.cluster_id,
                "trust_score": trust,
            }

            metric = WalletMetric(
                wallet_id=wallet.id,
                calculated_at=now,
                trade_count_total=total_count,
                trade_count_30d=count_30d,
                trade_count_7d=count_7d,
                avg_entry_quality_30d=entry_quality_30d,
                avg_entry_quality_7d=entry_quality_7d,
                win_proxy_30d=win_proxy_30d,
                win_proxy_7d=win_proxy_7d,
                specialization_score=spec_score,
                trust_score=trust,
                score_json=json.dumps(score_details),
            )
            session.add(metric)

        logger.debug("Scored wallet %s: trust=%.3f", wallet.normalized_wallet[:12], trust or 0.0)

    def _compute_entry_quality(self, session, wallet_id: int, cutoff: datetime) -> float | None:
        """
        Entry quality: measures how close to optimal entry the wallet buys.
        Higher is better. Uses price deviation from eventual extremes as proxy.
        """
        trades = session.execute(
            select(WalletTrade).where(
                WalletTrade.wallet_id == wallet_id,
                WalletTrade.timestamp >= cutoff,
                WalletTrade.price.isnot(None),
                WalletTrade.side.in_(["buy", "BUY"]),
            )
        ).scalars().all()

        if not trades:
            return None

        qualities = []
        for t in trades:
            if t.price and 0 < t.price < 1:
                quality = 1.0 - t.price
                qualities.append(quality)

        return sum(qualities) / len(qualities) if qualities else None

    def _compute_win_proxy(self, session, wallet_id: int, cutoff: datetime) -> float | None:
        """
        Win proxy: fraction of buy trades where price < 0.5 (betting on underdog outcomes).
        This is a rough proxy; real win tracking requires market resolution data.
        """
        trades = session.execute(
            select(WalletTrade).where(
                WalletTrade.wallet_id == wallet_id,
                WalletTrade.timestamp >= cutoff,
                WalletTrade.price.isnot(None),
            )
        ).scalars().all()

        if not trades:
            return None

        favorable = sum(1 for t in trades if t.price and t.price < 0.6)
        return favorable / len(trades) if trades else None

    def _compute_specialization(self, session, wallet_id: int, basket_topic: str | None) -> float | None:
        """Fraction of wallet trades in markets matching their basket topic."""
        if not basket_topic:
            return 0.0

        total = session.execute(
            select(func.count(WalletTrade.id)).where(WalletTrade.wallet_id == wallet_id)
        ).scalar() or 0

        if total == 0:
            return 0.0

        topic_count = session.execute(
            select(func.count(WalletTrade.id)).where(
                WalletTrade.wallet_id == wallet_id,
                WalletTrade.market_id.isnot(None),
            ).join(Market).where(Market.topic == basket_topic)
        ).scalar() or 0

        return topic_count / total

    def _compute_trust_score(
        self,
        settings,
        win_proxy_7d: float | None,
        win_proxy_30d: float | None,
        entry_quality_7d: float | None,
        entry_quality_30d: float | None,
        specialization: float | None,
        is_bot: bool,
        cluster_id: str | None,
    ) -> float:
        """Composite trust score from weighted components."""
        score = 0.0
        total_weight = 0.0

        components = [
            (win_proxy_7d, settings.win_proxy_7d_weight),
            (win_proxy_30d, settings.win_proxy_30d_weight),
            (entry_quality_7d, settings.entry_quality_7d_weight),
            (entry_quality_30d, settings.entry_quality_30d_weight),
            (specialization, settings.specialization_bonus),
        ]

        for value, weight in components:
            if value is not None:
                score += value * weight
                total_weight += weight

        if total_weight > 0:
            score = score / total_weight
        else:
            score = 0.5

        if is_bot:
            score -= settings.bot_suspicion_penalty
        if cluster_id:
            score -= settings.cluster_duplication_penalty

        return max(0.0, min(1.0, score))

    def compute_all_wallets(self) -> int:
        """Compute metrics for all active wallets."""
        from app.services.wallet_registry_service import WalletRegistryService
        wallets = WalletRegistryService.get_active_wallets()
        count = 0
        for w in wallets:
            try:
                self.compute_metrics(w)
                count += 1
            except Exception as exc:
                logger.error("Failed to score wallet %s: %s", w.normalized_wallet[:12], exc)
        logger.info("Scored %d wallets", count)
        return count

    @staticmethod
    def get_latest_metric(wallet_id: int) -> WalletMetric | None:
        with get_db() as session:
            result = session.execute(
                select(WalletMetric)
                .where(WalletMetric.wallet_id == wallet_id)
                .order_by(WalletMetric.calculated_at.desc())
                .limit(1)
            ).scalar_one_or_none()
            if result:
                session.expunge(result)
            return result
