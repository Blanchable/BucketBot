"""Helpers for live-trading readiness checks, reconciliation, and risk enforcement."""
from __future__ import annotations

import json
import logging
from datetime import timedelta

from sqlalchemy import select, func

from app.config.settings import get_settings
from app.db.engine import get_db
from app.db.models import (
    LiveFill, LiveOrder, LivePosition, Market, MarketPrice, Signal,
)
from app.providers.clob_client import AuthenticatedClobClient, get_authenticated_clob_client
from app.utils.time_utils import utcnow

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Readiness validation
# ---------------------------------------------------------------------------

class LiveReadinessResult:
    """Container for live-trading readiness check results."""

    def __init__(self):
        self.private_key_set = False
        self.api_creds_set = False
        self.client_initialized = False
        self.connectivity_ok = False
        self.funder_address: str | None = None
        self.wallet_address: str | None = None
        self.is_eoa = True
        self.warnings: list[str] = []
        self.errors: list[str] = []

    @property
    def ready(self) -> bool:
        return self.client_initialized and self.connectivity_ok and not self.errors

    def summary(self) -> str:
        parts = []
        parts.append(f"Private key: {'OK' if self.private_key_set else 'MISSING'}")
        parts.append(f"API creds: {'OK' if self.api_creds_set else 'will derive'}")
        parts.append(f"Client init: {'OK' if self.client_initialized else 'FAILED'}")
        parts.append(f"Connectivity: {'OK' if self.connectivity_ok else 'FAILED'}")
        if self.wallet_address:
            parts.append(f"Wallet: {self.wallet_address}")
        if self.funder_address:
            parts.append(f"Funder: {self.funder_address}")
        if self.warnings:
            parts.append(f"Warnings: {'; '.join(self.warnings)}")
        if self.errors:
            parts.append(f"Errors: {'; '.join(self.errors)}")
        return " | ".join(parts)


def check_live_readiness() -> LiveReadinessResult:
    """Run all readiness checks for live trading."""
    result = LiveReadinessResult()
    settings = get_settings()

    result.private_key_set = bool(settings.poly_private_key)
    result.api_creds_set = settings.live_api_creds_present
    result.is_eoa = settings.poly_signature_type == 0
    result.funder_address = settings.poly_funder_address

    if not result.private_key_set:
        result.errors.append("POLY_PRIVATE_KEY is not configured")
        return result

    if settings.needs_proxy_config and not settings.poly_funder_address:
        result.errors.append(
            "POLY_FUNDER_ADDRESS is required for proxy/Magic wallet "
            f"(signature_type={settings.poly_signature_type})"
        )
        return result

    auth_client = get_authenticated_clob_client()
    ok = auth_client.initialize()
    result.client_initialized = ok

    if not ok:
        result.errors.append(f"Client init failed: {auth_client.init_error}")
        return result

    result.wallet_address = auth_client.get_account_address()

    conn_ok, conn_msg = auth_client.test_connectivity()
    result.connectivity_ok = conn_ok
    if not conn_ok:
        result.errors.append(conn_msg)

    if result.is_eoa:
        result.warnings.append(
            "EOA mode: ensure token allowances are set for the CTF Exchange "
            "contract before placing live orders"
        )

    logger.info("Live readiness check: %s", result.summary())
    return result


# ---------------------------------------------------------------------------
# Live risk enforcement (extends paper risk checks with live-specific limits)
# ---------------------------------------------------------------------------

class LiveRiskService:
    """Additional risk checks specific to live trading."""

    @staticmethod
    def can_place_live_order(
        market_id: int,
        direction: str,
        order_price: float,
        signal: Signal | None = None,
    ) -> tuple[bool, str]:
        """Validate that a new live order passes all risk gates."""
        settings = get_settings()

        if settings.kill_switch_active:
            return False, "Kill switch is active"

        with get_db() as session:
            open_orders = session.execute(
                select(func.count(LiveOrder.id)).where(
                    LiveOrder.status.in_(["pending", "open", "live"])
                )
            ).scalar() or 0

            if open_orders >= settings.live_max_open_orders:
                return False, f"Max open live orders reached ({open_orders}/{settings.live_max_open_orders})"

            open_positions = session.execute(
                select(func.count(LivePosition.id)).where(LivePosition.status == "open")
            ).scalar() or 0

            if open_positions >= settings.max_open_positions:
                return False, f"Max open positions reached ({open_positions}/{settings.max_open_positions})"

            dup = session.execute(
                select(LivePosition).where(
                    LivePosition.market_id == market_id,
                    LivePosition.direction == direction,
                    LivePosition.status == "open",
                )
            ).scalar_one_or_none()

            if dup:
                return False, f"Duplicate live position in {direction} for market {market_id}"

            today_start = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
            daily_loss = session.execute(
                select(func.sum(LivePosition.realized_pnl)).where(
                    LivePosition.closed_at >= today_start,
                    LivePosition.realized_pnl < 0,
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

        if signal and signal.current_price is not None:
            slippage = abs(order_price - signal.current_price)
            max_slip = settings.live_max_slippage_bps / 10000.0
            if slippage > max_slip:
                return False, (
                    f"Price slippage {slippage:.4f} exceeds max {max_slip:.4f} "
                    f"(signal={signal.current_price:.4f}, order={order_price:.4f})"
                )

        if signal and signal.spread_at_trigger is not None:
            if signal.spread_at_trigger > settings.max_spread:
                return False, f"Spread {signal.spread_at_trigger:.4f} exceeds max {settings.max_spread:.4f}"

        if signal and signal.cooked_delta is not None:
            if signal.cooked_delta > settings.max_cooked_delta:
                return False, f"Cooked delta {signal.cooked_delta:.4f} exceeds max {settings.max_cooked_delta:.4f}"

        return True, "OK"


# ---------------------------------------------------------------------------
# Order reconciliation
# ---------------------------------------------------------------------------

def reconcile_open_orders(auth_client: AuthenticatedClobClient) -> int:
    """
    Fetch open orders from the exchange and sync local DB state.
    Returns the number of orders reconciled.
    """
    if not auth_client.is_ready:
        return 0

    try:
        exchange_orders = auth_client.get_open_orders()
    except Exception as exc:
        logger.error("Failed to fetch open orders for reconciliation: %s", exc)
        return 0

    exchange_ids = set()
    reconciled = 0

    with get_db() as session:
        for eo in exchange_orders:
            eo_id = eo.get("id") or eo.get("orderID") or eo.get("order_id")
            if not eo_id:
                continue
            exchange_ids.add(eo_id)

            existing = session.execute(
                select(LiveOrder).where(LiveOrder.exchange_order_id == eo_id)
            ).scalar_one_or_none()

            if existing:
                new_status = _map_exchange_status(eo.get("status", ""))
                if existing.status != new_status:
                    existing.status = new_status
                    existing.updated_at = utcnow()
                    reconciled += 1
            else:
                token_id = eo.get("asset_id") or eo.get("token_id") or ""
                market = session.execute(
                    select(Market).where(
                        (Market.yes_token_id == token_id) | (Market.no_token_id == token_id)
                    )
                ).scalar_one_or_none()

                order = LiveOrder(
                    market_id=market.id if market else 0,
                    exchange_order_id=eo_id,
                    token_id=token_id,
                    side=eo.get("side", "BUY"),
                    price=float(eo.get("price", 0)),
                    size=float(eo.get("original_size") or eo.get("size", 0)),
                    order_type=eo.get("type", "GTC"),
                    status="open",
                    created_at=utcnow(),
                    raw_response_json=json.dumps(eo, default=str)[:4096],
                    notes="reconciled_on_startup",
                )
                session.add(order)
                reconciled += 1

        stale = session.execute(
            select(LiveOrder).where(
                LiveOrder.status.in_(["pending", "open", "live"]),
                LiveOrder.exchange_order_id.isnot(None),
                ~LiveOrder.exchange_order_id.in_(exchange_ids) if exchange_ids else LiveOrder.id > 0,
            )
        ).scalars().all()

        for order in stale:
            if order.exchange_order_id and order.exchange_order_id not in exchange_ids:
                order.status = "closed_unknown"
                order.updated_at = utcnow()
                reconciled += 1

    logger.info(
        "Order reconciliation: %d exchange orders, %d reconciled",
        len(exchange_orders), reconciled,
    )
    return reconciled


def reconcile_positions() -> int:
    """Re-derive live position state from filled orders."""
    reconciled = 0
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
                reconciled += 1

    logger.info("Position reconciliation: %d positions updated", reconciled)
    return reconciled


# ---------------------------------------------------------------------------
# Stale order cleanup
# ---------------------------------------------------------------------------

def cancel_stale_orders(auth_client: AuthenticatedClobClient) -> int:
    """Cancel live orders older than the stale threshold."""
    settings = get_settings()
    cancelled = 0
    cutoff = utcnow() - timedelta(seconds=settings.live_stale_order_seconds)

    with get_db() as session:
        stale = session.execute(
            select(LiveOrder).where(
                LiveOrder.status.in_(["pending", "open", "live"]),
                LiveOrder.created_at < cutoff,
            )
        ).scalars().all()

        for order in stale:
            if order.exchange_order_id:
                try:
                    auth_client.cancel_order(order.exchange_order_id)
                    order.status = "cancelled"
                    order.cancelled_at = utcnow()
                    cancelled += 1
                except Exception as exc:
                    logger.warning("Failed to cancel stale order %s: %s", order.exchange_order_id, exc)

    if cancelled:
        logger.info("Cancelled %d stale live orders", cancelled)
    return cancelled


# ---------------------------------------------------------------------------
# Live position/order counters
# ---------------------------------------------------------------------------

def get_live_open_order_count() -> int:
    with get_db() as session:
        return session.execute(
            select(func.count(LiveOrder.id)).where(LiveOrder.status.in_(["pending", "open", "live"]))
        ).scalar() or 0


def get_live_open_position_count() -> int:
    with get_db() as session:
        return session.execute(
            select(func.count(LivePosition.id)).where(LivePosition.status == "open")
        ).scalar() or 0


def get_live_daily_pnl() -> float:
    today_start = utcnow().replace(hour=0, minute=0, second=0, microsecond=0)
    with get_db() as session:
        result = session.execute(
            select(func.sum(LivePosition.realized_pnl)).where(
                LivePosition.closed_at >= today_start,
            )
        ).scalar()
        return result or 0.0


def _map_exchange_status(raw: str) -> str:
    """Normalise exchange order status to our internal status values."""
    raw = (raw or "").lower()
    mapping = {
        "live": "open",
        "open": "open",
        "matched": "filled",
        "filled": "filled",
        "cancelled": "cancelled",
        "canceled": "cancelled",
        "expired": "expired",
    }
    return mapping.get(raw, raw or "unknown")
