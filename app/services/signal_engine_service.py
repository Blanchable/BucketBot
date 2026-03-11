"""Core signal engine - detects basket consensus and generates trading signals.

Uses BasketMembership (accepted + manual) as the source of truth for topic baskets,
NOT the legacy Wallet.basket_topic field.
"""
from __future__ import annotations

import json
import logging
from datetime import timedelta

from sqlalchemy import select, func

from app.config.settings import get_settings
from app.db.engine import get_db
from app.db.models import (
    BasketMembership, BasketSnapshot, Market, MarketPrice, Signal, Wallet, WalletTrade,
)
from app.services.cluster_detection_service import ClusterDetectionService
from app.utils.time_utils import utcnow
from app.utils.stats import safe_median, price_band_width, time_band_seconds

logger = logging.getLogger(__name__)


class SignalEngineService:
    """Detects de-clustered basket consensus and generates signals."""

    def __init__(self):
        self._cluster_svc = ClusterDetectionService()

    async def evaluate_market(self, market: Market, topic: str) -> Signal | None:
        """Evaluate a single market for basket consensus signal."""
        settings = get_settings()

        if settings.kill_switch_active:
            return None

        with get_db() as session:
            cutoff = utcnow() - timedelta(seconds=settings.max_time_band_seconds)

            # Source of truth: accepted/manual BasketMembership rows
            accepted_ids = session.execute(
                select(BasketMembership.wallet_id).where(
                    BasketMembership.topic == topic,
                    BasketMembership.status.in_(["accepted", "manual"]),
                )
            ).scalars().all()

            if not accepted_ids:
                return None

            active_wallets = session.execute(
                select(Wallet).where(
                    Wallet.id.in_(accepted_ids),
                    Wallet.is_active == True,
                    Wallet.is_bot_suspect == False,
                )
            ).scalars().all()

            if len(active_wallets) < settings.min_independent_wallets:
                return None

            wallet_ids = [w.id for w in active_wallets]

            recent_trades = session.execute(
                select(WalletTrade).where(
                    WalletTrade.market_id == market.id,
                    WalletTrade.wallet_id.in_(wallet_ids),
                    WalletTrade.timestamp >= cutoff,
                    WalletTrade.price.isnot(None),
                ).order_by(WalletTrade.timestamp.desc())
            ).scalars().all()

            if not recent_trades:
                return None

            # Keep most recent trade per wallet on this market
            wallet_directions: dict[int, dict] = {}
            for t in recent_trades:
                wid = t.wallet_id
                if wid not in wallet_directions:
                    outcome = self._normalise_direction(t.outcome, t.side)
                    wallet_directions[wid] = {
                        "side": outcome,
                        "price": t.price,
                        "timestamp": t.timestamp.timestamp() if t.timestamp else 0,
                    }

            participating_ids = list(wallet_directions.keys())
            independent_count, cluster_adj = self._cluster_svc.get_independent_count(participating_ids)

            if independent_count < settings.min_independent_wallets:
                self._save_snapshot(session, market, topic, wallet_directions, independent_count, cluster_adj,
                                    cooked=False, candidate=False, reason="insufficient_independent")
                return None

            yes_entries = []
            no_entries = []
            for wid, info in wallet_directions.items():
                direction = (info["side"] or "").lower()
                if direction == "yes":
                    yes_entries.append(info)
                elif direction == "no":
                    no_entries.append(info)

            yes_count = len(yes_entries)
            no_count = len(no_entries)
            total = yes_count + no_count

            if total == 0:
                return None

            yes_pct = yes_count / total
            no_pct = no_count / total

            dominant_direction = "yes" if yes_pct >= no_pct else "no"
            dominant_pct = max(yes_pct, no_pct)
            dominant_entries = yes_entries if dominant_direction == "yes" else no_entries

            if dominant_pct < settings.consensus_threshold:
                self._save_snapshot(session, market, topic, wallet_directions, independent_count, cluster_adj,
                                    cooked=False, candidate=False, reason="below_consensus")
                return None

            prices = [e["price"] for e in dominant_entries if e["price"]]
            timestamps = [e["timestamp"] for e in dominant_entries if e["timestamp"]]

            band_w = price_band_width(prices)
            band_t = time_band_seconds(timestamps)

            if band_w is not None and band_w > settings.max_price_band_width:
                self._save_snapshot(session, market, topic, wallet_directions, independent_count, cluster_adj,
                                    cooked=False, candidate=False, reason="price_band_too_wide")
                return None

            if band_t is not None and band_t > settings.max_time_band_seconds:
                self._save_snapshot(session, market, topic, wallet_directions, independent_count, cluster_adj,
                                    cooked=False, candidate=False, reason="time_band_too_wide")
                return None

            latest_price = session.execute(
                select(MarketPrice)
                .where(MarketPrice.market_id == market.id)
                .order_by(MarketPrice.timestamp.desc())
                .limit(1)
            ).scalar_one_or_none()

            current_price = None
            current_spread = None
            if latest_price:
                if dominant_direction == "yes":
                    current_price = latest_price.mid_yes
                    current_spread = latest_price.spread_yes
                else:
                    current_price = latest_price.mid_no
                    current_spread = latest_price.spread_no

            median_entry = safe_median(prices) if prices else None

            cooked_delta = None
            if current_price is not None and median_entry is not None:
                cooked_delta = abs(current_price - median_entry)

            is_cooked = False
            cooked_reason = None

            if cooked_delta is not None and cooked_delta > settings.max_cooked_delta:
                is_cooked = True
                cooked_reason = "price_moved_too_far"

            if current_spread is not None and current_spread > settings.max_spread:
                is_cooked = True
                cooked_reason = "spread_too_wide"

            self._save_snapshot(
                session, market, topic, wallet_directions, independent_count, cluster_adj,
                cooked=is_cooked, candidate=not is_cooked,
                reason=cooked_reason or "signal_candidate",
                band_w=band_w, band_t=band_t,
                yes_count=yes_count, no_count=no_count,
                yes_pct=yes_pct, no_pct=no_pct,
                median_yes=safe_median([e["price"] for e in yes_entries if e["price"]]),
                median_no=safe_median([e["price"] for e in no_entries if e["price"]]),
            )

            if is_cooked:
                logger.info("Market %s cooked: %s (delta=%.4f)", market.title[:40], cooked_reason, cooked_delta or 0)
                return None

            last_signal = session.execute(
                select(Signal)
                .where(Signal.market_id == market.id)
                .order_by(Signal.created_at.desc())
                .limit(1)
            ).scalar_one_or_none()

            if last_signal:
                elapsed = (utcnow() - last_signal.created_at).total_seconds()
                if elapsed < settings.signal_cooldown_seconds:
                    return None

            confidence = dominant_pct * (independent_count / max(settings.min_independent_wallets, 1))
            confidence = min(1.0, confidence)

            signal = Signal(
                topic=topic,
                market_id=market.id,
                created_at=utcnow(),
                direction=dominant_direction,
                confidence=confidence,
                trigger_reason=f"basket_consensus_{dominant_direction}",
                basket_pct=dominant_pct,
                wallet_count=total,
                cluster_count=cluster_adj,
                price_band_width=band_w,
                time_band_seconds=band_t,
                current_price=current_price,
                median_basket_entry=median_entry,
                cooked_delta=cooked_delta,
                spread_at_trigger=current_spread,
                signal_status="active",
                metadata_json=json.dumps({
                    "yes_count": yes_count, "no_count": no_count,
                    "independent_count": independent_count,
                    "accepted_basket_size": len(accepted_ids),
                }),
            )
            session.add(signal)
            session.flush()
            session.expunge(signal)

            logger.info(
                "SIGNAL: %s %s @ %.2f%% consensus (%d independent wallets, delta=%.4f)",
                dominant_direction.upper(), market.title[:40], dominant_pct * 100,
                independent_count, cooked_delta or 0,
            )
            return signal

    @staticmethod
    def _normalise_direction(outcome: str | None, side: str | None) -> str:
        """Map trade outcome + side to canonical 'yes' or 'no'."""
        o = (outcome or "").lower().strip()
        if o in ("yes", "no"):
            return o
        s = (side or "").lower().strip()
        if s in ("buy", "yes"):
            return "yes"
        if s in ("sell", "no"):
            return "no"
        return "yes"

    def _save_snapshot(
        self, session, market, topic, wallet_directions, independent_count, cluster_adj,
        cooked, candidate, reason, band_w=None, band_t=None,
        yes_count=None, no_count=None, yes_pct=None, no_pct=None,
        median_yes=None, median_no=None,
    ):
        total = len(wallet_directions)
        if yes_count is None:
            yes_count = sum(1 for d in wallet_directions.values() if (d.get("side") or "").lower() == "yes")
        if no_count is None:
            no_count = total - yes_count
        if yes_pct is None:
            yes_pct = yes_count / total if total else 0
        if no_pct is None:
            no_pct = no_count / total if total else 0

        snap = BasketSnapshot(
            topic=topic,
            market_id=market.id,
            snapshot_time=utcnow(),
            independent_wallet_count=independent_count,
            yes_count=yes_count,
            no_count=no_count,
            yes_pct=yes_pct,
            no_pct=no_pct,
            median_entry_yes=median_yes,
            median_entry_no=median_no,
            price_band_width=band_w,
            time_band_seconds=band_t,
            cluster_adjustment_count=cluster_adj,
            cooked_flag=cooked,
            signal_candidate_flag=candidate,
            snapshot_json=json.dumps({"reason": reason}),
        )
        session.add(snap)

    async def evaluate_all_markets(self) -> list[Signal]:
        """Evaluate all active markets across watched topics."""
        settings = get_settings()
        signals: list[Signal] = []

        from app.services.market_discovery_service import MarketDiscoveryService

        for topic in settings.topic_list:
            markets = MarketDiscoveryService.get_active_markets(topic=topic)
            for market in markets:
                try:
                    sig = await self.evaluate_market(market, topic)
                    if sig:
                        signals.append(sig)
                except Exception as exc:
                    logger.error("Signal eval failed for market %s: %s", market.id, exc)

        return signals

    @staticmethod
    def get_recent_signals(limit: int = 50) -> list[Signal]:
        with get_db() as session:
            result = session.execute(
                select(Signal).order_by(Signal.created_at.desc()).limit(limit)
            ).scalars().all()
            session.expunge_all()
            return list(result)

    @staticmethod
    def get_today_signal_count() -> int:
        today_start = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        with get_db() as session:
            return session.execute(
                select(func.count(Signal.id)).where(Signal.created_at >= today_start)
            ).scalar() or 0
