"""Service for computing wallet metrics and trust scores.

Semantic note on legacy DB column names:
  - win_proxy_7d / win_proxy_30d now stores *resolved_win_rate* (wins / resolved bets)
  - avg_entry_quality_7d / avg_entry_quality_30d now stores *avg_entry_edge*
    (how much better than the final outcome price the wallet entered)
  Column names are kept for backward compatibility with existing databases.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta

from sqlalchemy import select, func

from app.config.settings import get_settings
from app.db.engine import get_db
from app.db.models import Market, Wallet, WalletMetric, WalletTrade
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

            resolved_wr_7d = self._resolved_win_rate(session, wallet.id, cutoff_7d)
            resolved_wr_30d = self._resolved_win_rate(session, wallet.id, cutoff_30d)

            entry_edge_7d = self._avg_entry_edge(session, wallet.id, cutoff_7d)
            entry_edge_30d = self._avg_entry_edge(session, wallet.id, cutoff_30d)

            markout = self._unresolved_markout(session, wallet.id, cutoff_30d)

            spec_score = self._compute_specialization(session, wallet.id)

            trust = self._compute_trust_score(
                settings=settings,
                resolved_wr_7d=resolved_wr_7d,
                resolved_wr_30d=resolved_wr_30d,
                entry_edge_7d=entry_edge_7d,
                entry_edge_30d=entry_edge_30d,
                specialization=spec_score,
                is_bot=wallet.is_bot_suspect,
                cluster_id=wallet.cluster_id,
            )

            score_details = {
                "resolved_win_rate_7d": resolved_wr_7d,
                "resolved_win_rate_30d": resolved_wr_30d,
                "avg_entry_edge_7d": entry_edge_7d,
                "avg_entry_edge_30d": entry_edge_30d,
                "unresolved_markout_30d": markout,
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
                avg_entry_quality_30d=entry_edge_30d,
                avg_entry_quality_7d=entry_edge_7d,
                win_proxy_30d=resolved_wr_30d,
                win_proxy_7d=resolved_wr_7d,
                specialization_score=spec_score,
                trust_score=trust,
                score_json=json.dumps(score_details),
            )
            session.add(metric)

        logger.debug("Scored wallet %s: trust=%.3f", wallet.normalized_wallet[:12], trust or 0.0)

    # ------------------------------------------------------------------ #
    # Resolved win rate: wins / resolved bets in window
    # ------------------------------------------------------------------ #

    def _resolved_win_rate(self, session, wallet_id: int, cutoff: datetime) -> float | None:
        """
        True win rate from resolved markets only.
        A 'win' means the wallet bought the outcome that the market resolved to.
        We detect resolution via Market.closed == True.
        """
        trades = session.execute(
            select(WalletTrade).where(
                WalletTrade.wallet_id == wallet_id,
                WalletTrade.timestamp >= cutoff,
                WalletTrade.price.isnot(None),
                WalletTrade.market_id.isnot(None),
            ).join(Market).where(Market.closed == True)
        ).scalars().all()

        if not trades:
            return None

        wins = 0
        total = 0
        seen_markets: set[int] = set()
        for t in trades:
            if t.market_id in seen_markets:
                continue
            seen_markets.add(t.market_id)
            total += 1

            market = session.get(Market, t.market_id)
            if not market or not market.metadata_json:
                continue

            resolved_outcome = self._extract_resolved_outcome(market)
            if resolved_outcome is None:
                continue

            trade_outcome = self._normalise_outcome(t.outcome, t.side)
            if trade_outcome == resolved_outcome:
                wins += 1

        if total == 0:
            return None
        return wins / total

    # ------------------------------------------------------------------ #
    # Entry edge: how much better than final price the wallet entered
    # ------------------------------------------------------------------ #

    def _avg_entry_edge(self, session, wallet_id: int, cutoff: datetime) -> float | None:
        """
        For resolved markets, compare the wallet's buy price to the final
        outcome value (1.0 for the winning side, 0.0 for the losing side).
        Edge = final_value - entry_price  (positive means profitable entry).
        """
        trades = session.execute(
            select(WalletTrade).where(
                WalletTrade.wallet_id == wallet_id,
                WalletTrade.timestamp >= cutoff,
                WalletTrade.price.isnot(None),
                WalletTrade.market_id.isnot(None),
            ).join(Market).where(Market.closed == True)
        ).scalars().all()

        if not trades:
            return None

        edges: list[float] = []
        for t in trades:
            if not t.price or t.price <= 0 or t.price >= 1:
                continue
            market = session.get(Market, t.market_id)
            if not market:
                continue
            resolved_outcome = self._extract_resolved_outcome(market)
            if resolved_outcome is None:
                continue

            trade_outcome = self._normalise_outcome(t.outcome, t.side)
            final_value = 1.0 if trade_outcome == resolved_outcome else 0.0
            edge = final_value - t.price
            edges.append(edge)

        if not edges:
            return None
        return sum(edges) / len(edges)

    # ------------------------------------------------------------------ #
    # Unresolved markout: NOT called win rate — labeled clearly
    # ------------------------------------------------------------------ #

    def _unresolved_markout(self, session, wallet_id: int, cutoff: datetime) -> float | None:
        """
        For unresolved markets, compute average (current_mid - entry_price) as a
        crude mark-to-market metric.  This is NOT a win rate.
        """
        from app.db.models import MarketPrice

        trades = session.execute(
            select(WalletTrade).where(
                WalletTrade.wallet_id == wallet_id,
                WalletTrade.timestamp >= cutoff,
                WalletTrade.price.isnot(None),
                WalletTrade.market_id.isnot(None),
            ).join(Market).where(Market.closed == False, Market.active == True)
        ).scalars().all()

        if not trades:
            return None

        markouts: list[float] = []
        price_cache: dict[int, float | None] = {}
        for t in trades:
            if not t.price or t.price <= 0 or t.price >= 1 or t.market_id is None:
                continue
            if t.market_id not in price_cache:
                latest = session.execute(
                    select(MarketPrice)
                    .where(MarketPrice.market_id == t.market_id)
                    .order_by(MarketPrice.timestamp.desc())
                    .limit(1)
                ).scalar_one_or_none()
                if latest:
                    outcome = self._normalise_outcome(t.outcome, t.side)
                    price_cache[t.market_id] = latest.mid_yes if outcome == "yes" else latest.mid_no
                else:
                    price_cache[t.market_id] = None

            mid = price_cache.get(t.market_id)
            if mid is not None:
                markouts.append(mid - t.price)

        if not markouts:
            return None
        return sum(markouts) / len(markouts)

    # ------------------------------------------------------------------ #
    # Specialization
    # ------------------------------------------------------------------ #

    def _compute_specialization(self, session, wallet_id: int) -> float | None:
        """
        Fraction of wallet trades in markets matching any of their accepted
        topic memberships.
        """
        from app.db.models import BasketMembership

        total = session.execute(
            select(func.count(WalletTrade.id)).where(WalletTrade.wallet_id == wallet_id)
        ).scalar() or 0

        if total == 0:
            return 0.0

        accepted_topics = session.execute(
            select(BasketMembership.topic).where(
                BasketMembership.wallet_id == wallet_id,
                BasketMembership.status.in_(["accepted", "manual"]),
            )
        ).scalars().all()

        if not accepted_topics:
            return 0.0

        topic_count = session.execute(
            select(func.count(WalletTrade.id)).where(
                WalletTrade.wallet_id == wallet_id,
                WalletTrade.market_id.isnot(None),
            ).join(Market).where(Market.topic.in_(accepted_topics))
        ).scalar() or 0

        return topic_count / total

    # ------------------------------------------------------------------ #
    # Composite trust score
    # ------------------------------------------------------------------ #

    def _compute_trust_score(
        self,
        settings,
        resolved_wr_7d: float | None,
        resolved_wr_30d: float | None,
        entry_edge_7d: float | None,
        entry_edge_30d: float | None,
        specialization: float | None,
        is_bot: bool,
        cluster_id: str | None,
    ) -> float:
        score = 0.0
        total_weight = 0.0

        components = [
            (resolved_wr_7d, settings.win_proxy_7d_weight),
            (resolved_wr_30d, settings.win_proxy_30d_weight),
            (self._edge_to_score(entry_edge_7d), settings.entry_quality_7d_weight),
            (self._edge_to_score(entry_edge_30d), settings.entry_quality_30d_weight),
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

    @staticmethod
    def _edge_to_score(edge: float | None) -> float | None:
        """Convert signed edge (-1..+1) to a 0..1 score for trust composition."""
        if edge is None:
            return None
        return max(0.0, min(1.0, 0.5 + edge))

    # ------------------------------------------------------------------ #
    # Resolution helpers
    # ------------------------------------------------------------------ #

    @staticmethod
    def _extract_resolved_outcome(market: Market) -> str | None:
        """
        Determine which outcome won for a resolved market.
        Inspects metadata_json for resolution fields.
        Returns 'yes' or 'no', or None if unknown.
        """
        if not market.metadata_json:
            return None
        try:
            meta = json.loads(market.metadata_json)
        except (json.JSONDecodeError, TypeError):
            return None

        winner = meta.get("winner") or meta.get("resolved_to") or meta.get("resolution")
        if winner:
            w = str(winner).lower().strip()
            if w in ("yes", "true", "1", "1.0"):
                return "yes"
            if w in ("no", "false", "0", "0.0"):
                return "no"

        tokens = meta.get("tokens") or []
        for tok in tokens:
            if isinstance(tok, dict):
                outcome = (tok.get("outcome") or "").lower()
                price = tok.get("price")
                if price is not None:
                    try:
                        if float(price) >= 0.95 and outcome in ("yes", "no"):
                            return outcome
                    except (ValueError, TypeError):
                        pass

        return None

    @staticmethod
    def _normalise_outcome(outcome: str | None, side: str | None) -> str:
        """Map trade outcome/side to canonical 'yes' or 'no'."""
        o = (outcome or "").lower().strip()
        if o in ("yes", "no"):
            return o
        s = (side or "").lower().strip()
        if s in ("buy", "yes"):
            return "yes"
        if s in ("sell", "no"):
            return "no"
        return "yes"

    # ------------------------------------------------------------------ #
    # Batch
    # ------------------------------------------------------------------ #

    def compute_all_wallets(self) -> int:
        """Compute metrics for all active wallets."""
        from app.services.wallet_registry_service import WalletRegistryService
        wallets = WalletRegistryService.get_all_wallets()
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
