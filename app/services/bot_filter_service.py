"""Heuristic bot detection for noisy/automated wallets."""
from __future__ import annotations

import logging
from collections import defaultdict
from datetime import timedelta

from sqlalchemy import select, func

from app.config.settings import get_settings
from app.db.engine import get_db
from app.db.models import Wallet, WalletTrade
from app.utils.time_utils import utcnow

logger = logging.getLogger(__name__)


class BotFilterService:
    """Flags wallets that exhibit bot-like trading patterns."""

    def scan_wallet(self, wallet: Wallet) -> tuple[bool, list[str]]:
        """
        Analyze a wallet for bot-like behavior.
        Returns (is_suspect, list of reasons).
        """
        settings = get_settings()
        reasons: list[str] = []

        with get_db() as session:
            cutoff_1h = utcnow() - timedelta(hours=1)
            cutoff_24h = utcnow() - timedelta(hours=24)

            count_1h = session.execute(
                select(func.count(WalletTrade.id)).where(
                    WalletTrade.wallet_id == wallet.id,
                    WalletTrade.timestamp >= cutoff_1h,
                )
            ).scalar() or 0

            if count_1h >= settings.bot_trade_count_1h_threshold:
                reasons.append(f"high_frequency_1h ({count_1h} trades)")

            recent_trades = session.execute(
                select(WalletTrade).where(
                    WalletTrade.wallet_id == wallet.id,
                    WalletTrade.timestamp >= cutoff_24h,
                ).order_by(WalletTrade.timestamp)
            ).scalars().all()

            if len(recent_trades) >= 10:
                tiny_count = sum(1 for t in recent_trades if t.size and t.size < 1.0)
                if tiny_count / len(recent_trades) > 0.8:
                    reasons.append(f"many_tiny_trades ({tiny_count}/{len(recent_trades)})")

            if len(recent_trades) >= 4:
                market_trades = defaultdict(list)
                for t in recent_trades:
                    if t.market_id:
                        market_trades[t.market_id].append(t)

                for mid, trades in market_trades.items():
                    if len(trades) >= 4:
                        buys = sum(1 for t in trades if (t.side or "").lower() in ("buy", "yes"))
                        sells = len(trades) - buys
                        churn_ratio = min(buys, sells) / max(buys, sells) if max(buys, sells) > 0 else 0
                        if churn_ratio > settings.bot_churn_ratio_threshold:
                            reasons.append(f"market_churn ({mid})")
                            break

            for i in range(1, len(recent_trades)):
                t1 = recent_trades[i - 1]
                t2 = recent_trades[i]
                if t1.timestamp and t2.timestamp:
                    gap = (t2.timestamp - t1.timestamp).total_seconds()
                    if 0 < gap < settings.bot_min_hold_seconds and t1.market_id == t2.market_id:
                        if (t1.side or "").lower() != (t2.side or "").lower():
                            reasons.append("low_hold_time")
                            break

        is_suspect = len(reasons) >= 2
        return is_suspect, reasons

    def scan_all_wallets(self) -> int:
        """Scan all wallets and update bot suspect flags."""
        from app.services.wallet_registry_service import WalletRegistryService

        wallets = WalletRegistryService.get_all_wallets()
        flagged = 0

        for w in wallets:
            try:
                is_suspect, reasons = self.scan_wallet(w)
                if is_suspect != w.is_bot_suspect:
                    with get_db() as session:
                        wallet = session.get(Wallet, w.id)
                        if wallet:
                            wallet.is_bot_suspect = is_suspect
                            if is_suspect:
                                wallet.notes = (wallet.notes or "") + f" [BOT: {', '.join(reasons)}]"
                    if is_suspect:
                        flagged += 1
                        logger.info("Flagged wallet %s as bot: %s", w.normalized_wallet[:12], reasons)
            except Exception as exc:
                logger.error("Bot scan failed for wallet %s: %s", w.normalized_wallet[:12], exc)

        logger.info("Bot scan complete: %d wallets flagged", flagged)
        return flagged
