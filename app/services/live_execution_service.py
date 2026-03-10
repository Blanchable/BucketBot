"""Live trading execution service using py-clob-client."""
from __future__ import annotations

import json
import logging

from sqlalchemy import select

from app.config.settings import get_settings
from app.db.engine import get_db
from app.db.models import (
    LiveFill, LiveOrder, LivePosition, Market, MarketPrice, Signal,
)
from app.providers.clob_client import AuthenticatedClobClient, get_authenticated_clob_client
from app.services.live_helpers import LiveRiskService, cancel_stale_orders
from app.services.paper_execution_service import ExecutionInterface
from app.utils.time_utils import utcnow

logger = logging.getLogger(__name__)


class LiveExecutionService(ExecutionInterface):
    """
    Live execution adapter that places real orders through the Polymarket CLOB.
    Implements the same interface as PaperExecutionService so the signal engine
    can switch between paper and live with no code changes.
    """

    def __init__(self):
        self._auth_client: AuthenticatedClobClient = get_authenticated_clob_client()
        self._risk = LiveRiskService()
        self._armed = False

    @property
    def is_armed(self) -> bool:
        return self._armed and self._auth_client.is_ready

    def arm(self) -> tuple[bool, str]:
        """
        Initialise and validate the authenticated client.
        Must be called explicitly before any orders can be placed.
        """
        settings = get_settings()

        if settings.app_mode != "live":
            return False, "App is not in live mode"

        if not settings.live_credentials_present:
            return False, "Live credentials are not configured"

        ok = self._auth_client.initialize()
        if not ok:
            return False, f"Client init failed: {self._auth_client.init_error}"

        conn_ok, conn_msg = self._auth_client.test_connectivity()
        if not conn_ok:
            return False, f"Connectivity test failed: {conn_msg}"

        self._armed = True
        logger.warning("LIVE EXECUTION SERVICE ARMED")
        return True, "Armed successfully"

    def disarm(self) -> None:
        self._armed = False
        logger.warning("LIVE EXECUTION SERVICE DISARMED")

    # ---- ExecutionInterface ----

    async def place_order(self, signal: Signal) -> int | None:
        """Place a real limit order on the Polymarket CLOB."""
        settings = get_settings()

        if not self.is_armed:
            logger.error("Live order rejected: service is not armed")
            return None

        if settings.kill_switch_active:
            logger.warning("Live order rejected: kill switch active")
            return None

        market = self._resolve_market(signal.market_id)
        if not market:
            logger.error("Live order rejected: market %d not found in DB", signal.market_id)
            return None

        token_id = market.yes_token_id if signal.direction == "yes" else market.no_token_id
        if not token_id:
            logger.error(
                "Live order rejected: no %s token_id for market %d",
                signal.direction, signal.market_id,
            )
            return None

        neg_risk = self._is_neg_risk(market)
        tick_size = self._get_tick_size(market)

        order_price = self._compute_order_price(signal, settings)

        allowed, reason = self._risk.can_place_live_order(
            market_id=signal.market_id,
            direction=signal.direction,
            order_price=order_price,
            signal=signal,
        )
        if not allowed:
            logger.info("Live order blocked by risk: %s", reason)
            return None

        order_size = settings.live_default_size

        order_price = self._round_to_tick(order_price, tick_size)

        with get_db() as session:
            db_order = LiveOrder(
                signal_id=signal.id,
                market_id=signal.market_id,
                token_id=token_id,
                side="BUY",
                price=order_price,
                size=order_size,
                order_type=settings.live_order_type,
                status="pending",
                created_at=utcnow(),
                raw_request_json=json.dumps({
                    "token_id": token_id,
                    "price": order_price,
                    "size": order_size,
                    "side": "BUY",
                    "order_type": settings.live_order_type,
                    "neg_risk": neg_risk,
                    "tick_size": tick_size,
                    "direction": signal.direction,
                }),
            )
            session.add(db_order)
            session.flush()
            local_order_id = db_order.id

        try:
            resp = self._auth_client.create_and_post_order(
                token_id=token_id,
                price=order_price,
                size=order_size,
                side="BUY",
                order_type=settings.live_order_type,
                neg_risk=neg_risk,
                tick_size=tick_size,
            )
        except Exception as exc:
            logger.error("LIVE ORDER FAILED: %s", exc)
            with get_db() as session:
                db_order = session.get(LiveOrder, local_order_id)
                if db_order:
                    db_order.status = "error"
                    db_order.notes = str(exc)[:1024]
                    db_order.raw_response_json = json.dumps({"error": str(exc)})
            return None

        exchange_order_id = None
        if isinstance(resp, dict):
            exchange_order_id = resp.get("orderID") or resp.get("id") or resp.get("order_id")

        with get_db() as session:
            db_order = session.get(LiveOrder, local_order_id)
            if db_order:
                db_order.exchange_order_id = exchange_order_id
                db_order.status = "open" if exchange_order_id else "error"
                db_order.raw_response_json = json.dumps(resp, default=str)[:4096]
                db_order.updated_at = utcnow()

        if exchange_order_id:
            logger.info(
                "LIVE ORDER PLACED: %s %s @ %.4f x %.2f (exchange_id=%s)",
                signal.direction, token_id[:16], order_price, order_size, exchange_order_id,
            )

            with get_db() as session:
                position = LivePosition(
                    market_id=signal.market_id,
                    token_id=token_id,
                    direction=signal.direction,
                    opened_at=utcnow(),
                    entry_price=order_price,
                    size=order_size,
                    status="open",
                    entry_order_id=local_order_id,
                )
                session.add(position)

            return local_order_id

        logger.error("LIVE ORDER: no exchange order ID in response")
        return None

    async def cancel_order(self, order_id: int) -> bool:
        """Cancel a live order by local DB ID."""
        if not self._auth_client.is_ready:
            return False

        with get_db() as session:
            db_order = session.get(LiveOrder, order_id)
            if not db_order or not db_order.exchange_order_id:
                return False
            exchange_id = db_order.exchange_order_id

        try:
            self._auth_client.cancel_order(exchange_id)
        except Exception as exc:
            logger.error("Failed to cancel live order %s: %s", exchange_id, exc)
            return False

        with get_db() as session:
            db_order = session.get(LiveOrder, order_id)
            if db_order:
                db_order.status = "cancelled"
                db_order.cancelled_at = utcnow()

        logger.info("LIVE ORDER CANCELLED: local_id=%d, exchange_id=%s", order_id, exchange_id)
        return True

    async def cancel_all(self) -> int:
        """Cancel all open live orders."""
        if not self._auth_client.is_ready:
            return 0

        try:
            self._auth_client.cancel_all_orders()
        except Exception as exc:
            logger.error("Cancel all live orders failed: %s", exc)
            return 0

        cancelled = 0
        with get_db() as session:
            open_orders = session.execute(
                select(LiveOrder).where(LiveOrder.status.in_(["pending", "open", "live"]))
            ).scalars().all()
            for order in open_orders:
                order.status = "cancelled"
                order.cancelled_at = utcnow()
                cancelled += 1

        logger.warning("CANCELLED ALL LIVE ORDERS: %d orders", cancelled)
        return cancelled

    async def check_exits(self) -> int:
        """Check live positions for exit conditions and close if needed."""
        settings = get_settings()
        closed = 0

        with get_db() as session:
            open_positions = session.execute(
                select(LivePosition).where(LivePosition.status == "open")
            ).scalars().all()

            for pos in open_positions:
                market = session.get(Market, pos.market_id)

                if market and market.closed:
                    pos.status = "closed"
                    pos.closed_at = utcnow()
                    pos.metadata_json = json.dumps({"exit_reason": "market_resolved"})
                    closed += 1
                    logger.info("Live position %d closed: market resolved", pos.id)
                    continue

                latest_price = session.execute(
                    select(MarketPrice)
                    .where(MarketPrice.market_id == pos.market_id)
                    .order_by(MarketPrice.timestamp.desc())
                    .limit(1)
                ).scalar_one_or_none()

                current_mid = None
                if latest_price:
                    current_mid = latest_price.mid_yes if pos.direction == "yes" else latest_price.mid_no

                if current_mid is None:
                    continue

                pnl_pct = (current_mid - pos.entry_price) / pos.entry_price if pos.entry_price else 0
                exit_reason = None

                if pnl_pct >= settings.paper_target_profit_pct:
                    exit_reason = "target_profit"
                elif pnl_pct <= -settings.paper_stop_loss_pct:
                    exit_reason = "stop_loss"

                if exit_reason:
                    realized = (current_mid - pos.entry_price) * pos.size
                    pos.exit_price = current_mid
                    pos.realized_pnl = round(realized, 4)
                    pos.closed_at = utcnow()
                    pos.status = "closed"
                    pos.metadata_json = json.dumps({"exit_reason": exit_reason})
                    closed += 1
                    logger.info(
                        "Live position %d closed (%s): PnL=%.4f, reason=%s",
                        pos.id, pos.direction, realized, exit_reason,
                    )

        if self._auth_client.is_ready:
            cancel_stale_orders(self._auth_client)

        return closed

    async def get_open_positions(self) -> list:
        with get_db() as session:
            result = session.execute(
                select(LivePosition).where(LivePosition.status == "open")
            ).scalars().all()
            session.expunge_all()
            return list(result)

    # ---- Helpers ----

    @staticmethod
    def _resolve_market(market_id: int) -> Market | None:
        with get_db() as session:
            m = session.get(Market, market_id)
            if m:
                session.expunge(m)
            return m

    @staticmethod
    def _is_neg_risk(market: Market) -> bool:
        """Determine negRisk from stored market metadata."""
        if market.metadata_json:
            try:
                meta = json.loads(market.metadata_json)
                return bool(meta.get("negRisk") or meta.get("neg_risk"))
            except (json.JSONDecodeError, TypeError):
                pass
        return False

    @staticmethod
    def _get_tick_size(market: Market) -> str:
        """Extract tick size from stored market metadata, defaulting to 0.01."""
        if market.metadata_json:
            try:
                meta = json.loads(market.metadata_json)
                ts = meta.get("minimum_tick_size") or meta.get("tickSize")
                if ts:
                    return str(ts)
            except (json.JSONDecodeError, TypeError):
                pass
        return "0.01"

    @staticmethod
    def _compute_order_price(signal: Signal, settings) -> float:
        """Determine limit price from signal data."""
        base = signal.current_price or signal.median_basket_entry or 0.5
        slippage = settings.live_max_slippage_bps / 10000.0 / 2
        price = base + slippage
        return max(0.01, min(0.99, price))

    @staticmethod
    def _round_to_tick(price: float, tick_size: str) -> float:
        tick = float(tick_size)
        if tick <= 0:
            tick = 0.01
        rounded = round(round(price / tick) * tick, 4)
        return max(0.01, min(0.99, rounded))

    # ---- Static queries ----

    @staticmethod
    def get_all_live_orders(limit: int = 100) -> list[LiveOrder]:
        with get_db() as session:
            result = session.execute(
                select(LiveOrder).order_by(LiveOrder.created_at.desc()).limit(limit)
            ).scalars().all()
            session.expunge_all()
            return list(result)

    @staticmethod
    def get_all_live_positions(limit: int = 100) -> list[LivePosition]:
        with get_db() as session:
            result = session.execute(
                select(LivePosition).order_by(LivePosition.opened_at.desc()).limit(limit)
            ).scalars().all()
            session.expunge_all()
            return list(result)

    async def shutdown(self) -> None:
        """Graceful shutdown: optionally cancel all open orders."""
        settings = get_settings()
        if settings.live_cancel_on_shutdown and self._auth_client.is_ready:
            logger.warning("LIVE SHUTDOWN: cancelling all open orders per LIVE_CANCEL_ON_SHUTDOWN")
            await self.cancel_all()
        self.disarm()
