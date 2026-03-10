"""Risk management service."""
from __future__ import annotations

import logging
from datetime import timedelta

from sqlalchemy import select, func

from app.config.settings import get_settings
from app.db.engine import get_db
from app.db.models import PaperPosition, PaperOrder, Signal
from app.utils.time_utils import utcnow

logger = logging.getLogger(__name__)


class RiskService:
    """Enforces risk limits for paper and live trading."""

    def can_open_position(self, market_id: int, direction: str) -> tuple[bool, str]:
        """Check if a new position is allowed."""
        settings = get_settings()

        if settings.kill_switch_active:
            return False, "Kill switch is active"

        with get_db() as session:
            open_count = session.execute(
                select(func.count(PaperPosition.id)).where(PaperPosition.status == "open")
            ).scalar() or 0

            if open_count >= settings.max_open_positions:
                return False, f"Max open positions reached ({open_count}/{settings.max_open_positions})"

            duplicate = session.execute(
                select(PaperPosition).where(
                    PaperPosition.market_id == market_id,
                    PaperPosition.direction == direction,
                    PaperPosition.status == "open",
                )
            ).scalar_one_or_none()

            if duplicate:
                return False, f"Duplicate position in same direction for market {market_id}"

            today_start = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
            daily_loss = session.execute(
                select(func.sum(PaperPosition.pnl)).where(
                    PaperPosition.closed_at >= today_start,
                    PaperPosition.pnl < 0,
                )
            ).scalar() or 0.0

            if abs(daily_loss) >= settings.max_daily_loss:
                return False, f"Daily loss limit reached (${abs(daily_loss):.2f}/${settings.max_daily_loss:.2f})"

            cutoff = utcnow() - timedelta(hours=1)
            recent_signals = session.execute(
                select(func.count(Signal.id)).where(
                    Signal.market_id == market_id,
                    Signal.created_at >= cutoff,
                )
            ).scalar() or 0

            if recent_signals >= settings.max_signals_per_market_per_hour:
                return False, f"Signal rate limit for market {market_id}"

        return True, "OK"

    @staticmethod
    def get_open_position_count() -> int:
        with get_db() as session:
            return session.execute(
                select(func.count(PaperPosition.id)).where(PaperPosition.status == "open")
            ).scalar() or 0

    @staticmethod
    def get_daily_pnl() -> float:
        today_start = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
        with get_db() as session:
            result = session.execute(
                select(func.sum(PaperPosition.pnl)).where(
                    PaperPosition.closed_at >= today_start,
                )
            ).scalar()
            return result or 0.0

    @staticmethod
    def get_total_unrealized_pnl() -> float:
        """Sum of estimated unrealized PnL across open positions. Placeholder."""
        return 0.0
