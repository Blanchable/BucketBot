"""Paper trading execution engine."""
from __future__ import annotations

import logging
from datetime import timedelta

from sqlalchemy import select

from app.config.settings import get_settings
from app.db.engine import get_db
from app.db.models import Market, MarketPrice, PaperOrder, PaperPosition, Signal
from app.services.risk_service import RiskService
from app.utils.time_utils import utcnow

logger = logging.getLogger(__name__)


class ExecutionInterface:
    """Abstract interface for execution adapters (paper & live)."""

    async def place_order(self, signal: Signal) -> int | None:
        raise NotImplementedError

    async def cancel_order(self, order_id: int) -> bool:
        raise NotImplementedError

    async def check_exits(self) -> int:
        raise NotImplementedError

    async def get_open_positions(self) -> list[PaperPosition]:
        raise NotImplementedError


class PaperExecutionService(ExecutionInterface):
    """Simulates order execution in paper mode."""

    def __init__(self):
        self._risk = RiskService()

    async def place_order(self, signal: Signal) -> int | None:
        """Create a simulated order from a signal."""
        settings = get_settings()

        allowed, reason = self._risk.can_open_position(signal.market_id, signal.direction)
        if not allowed:
            logger.info("Paper order blocked: %s", reason)
            return None

        fill_price = self._simulate_fill(signal, settings)

        with get_db() as session:
            order = PaperOrder(
                signal_id=signal.id,
                market_id=signal.market_id,
                created_at=utcnow(),
                side="buy",
                outcome=signal.direction,
                requested_price=signal.current_price,
                simulated_fill_price=fill_price,
                size=settings.paper_default_size,
                status="filled",
                notes=f"Paper fill via {settings.paper_fill_mode}",
            )
            session.add(order)
            session.flush()

            position = PaperPosition(
                market_id=signal.market_id,
                opened_at=utcnow(),
                direction=signal.direction,
                entry_price=fill_price,
                size=settings.paper_default_size,
                status="open",
            )
            session.add(position)
            session.flush()

            order_id = order.id
            logger.info(
                "Paper order filled: %s %s @ %.4f (size=%.2f)",
                signal.direction, signal.market_id, fill_price, settings.paper_default_size,
            )
            return order_id

    def _simulate_fill(self, signal: Signal, settings) -> float:
        """Simulate a fill price based on configured mode."""
        base_price = signal.current_price or signal.median_basket_entry or 0.5
        slippage = settings.paper_slippage_bps / 10000.0

        if settings.paper_fill_mode == "best_ask":
            spread = signal.spread_at_trigger or 0.02
            fill = base_price + spread / 2 + slippage
        elif settings.paper_fill_mode == "mid_penalty":
            fill = base_price + slippage
        else:
            fill = base_price + slippage

        return round(max(0.001, min(0.999, fill)), 6)

    async def check_exits(self) -> int:
        """Check all open positions for exit conditions."""
        settings = get_settings()
        closed = 0
        now = utcnow()

        with get_db() as session:
            open_positions = session.execute(
                select(PaperPosition).where(PaperPosition.status == "open")
            ).scalars().all()

            for pos in open_positions:
                latest_price_row = session.execute(
                    select(MarketPrice)
                    .where(MarketPrice.market_id == pos.market_id)
                    .order_by(MarketPrice.timestamp.desc())
                    .limit(1)
                ).scalar_one_or_none()

                current_mid = None
                if latest_price_row:
                    current_mid = latest_price_row.mid_yes if pos.direction == "yes" else latest_price_row.mid_no

                if current_mid is None:
                    current_mid = pos.entry_price

                pnl_pct = (current_mid - pos.entry_price) / pos.entry_price if pos.entry_price else 0
                exit_reason = None

                if pnl_pct >= settings.paper_target_profit_pct:
                    exit_reason = "target_profit"
                elif pnl_pct <= -settings.paper_stop_loss_pct:
                    exit_reason = "stop_loss"
                elif pos.opened_at and (now - pos.opened_at).total_seconds() > settings.paper_max_hold_seconds:
                    exit_reason = "max_hold_time"

                market = session.get(Market, pos.market_id)
                if market and market.closed:
                    exit_reason = "market_resolved"

                if exit_reason:
                    pnl = (current_mid - pos.entry_price) * pos.size
                    pos.exit_price = current_mid
                    pos.pnl = round(pnl, 4)
                    pos.closed_at = now
                    pos.status = "closed"
                    pos.metadata_json = f'{{"exit_reason": "{exit_reason}"}}'
                    closed += 1
                    logger.info(
                        "Paper position closed (%s): PnL=%.4f, reason=%s",
                        pos.direction, pnl, exit_reason,
                    )

        return closed

    async def close_position(self, position_id: int, exit_price: float | None = None) -> bool:
        """Manually close a paper position."""
        with get_db() as session:
            pos = session.get(PaperPosition, position_id)
            if not pos or pos.status != "open":
                return False

            if exit_price is None:
                latest_price = session.execute(
                    select(MarketPrice)
                    .where(MarketPrice.market_id == pos.market_id)
                    .order_by(MarketPrice.timestamp.desc())
                    .limit(1)
                ).scalar_one_or_none()

                if latest_price:
                    exit_price = latest_price.mid_yes if pos.direction == "yes" else latest_price.mid_no
                else:
                    exit_price = pos.entry_price

            pnl = (exit_price - pos.entry_price) * pos.size
            pos.exit_price = exit_price
            pos.pnl = round(pnl, 4)
            pos.closed_at = utcnow()
            pos.status = "closed"
            pos.metadata_json = '{"exit_reason": "manual"}'
            logger.info("Paper position %d manually closed: PnL=%.4f", position_id, pnl)
            return True

    async def cancel_order(self, order_id: int) -> bool:
        with get_db() as session:
            order = session.get(PaperOrder, order_id)
            if order and order.status == "pending":
                order.status = "cancelled"
                return True
            return False

    async def get_open_positions(self) -> list[PaperPosition]:
        with get_db() as session:
            result = session.execute(
                select(PaperPosition).where(PaperPosition.status == "open")
            ).scalars().all()
            session.expunge_all()
            return list(result)

    @staticmethod
    def get_all_positions(limit: int = 100) -> list[PaperPosition]:
        with get_db() as session:
            result = session.execute(
                select(PaperPosition).order_by(PaperPosition.opened_at.desc()).limit(limit)
            ).scalars().all()
            session.expunge_all()
            return list(result)

    @staticmethod
    def get_all_orders(limit: int = 100) -> list[PaperOrder]:
        with get_db() as session:
            result = session.execute(
                select(PaperOrder).order_by(PaperOrder.created_at.desc()).limit(limit)
            ).scalars().all()
            session.expunge_all()
            return list(result)
