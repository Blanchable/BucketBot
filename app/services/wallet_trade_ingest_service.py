"""Service for ingesting wallet trade history from the Data API."""
from __future__ import annotations

import json
import logging
from typing import Any

from sqlalchemy import select

from app.db.engine import get_db
from app.db.models import Wallet, WalletTrade, Market
from app.providers.data_api_client import DataApiClient
from app.utils.time_utils import utcnow, parse_iso

logger = logging.getLogger(__name__)


class WalletTradeIngestService:
    """Fetches and stores wallet trade data."""

    def __init__(self):
        self._data_api = DataApiClient()

    async def ingest_wallet_trades(self, wallet: Wallet) -> int:
        """Fetch and store recent trades for a wallet."""
        trades = await self._data_api.fetch_wallet_all_trades(wallet.wallet_address)
        if not trades:
            return 0

        stored = 0
        with get_db() as session:
            w = session.get(Wallet, wallet.id)
            if not w:
                return 0

            for trade_data in trades:
                tx_hash = trade_data.get("transactionHash") or trade_data.get("id")
                if not tx_hash:
                    continue

                existing = session.execute(
                    select(WalletTrade).where(WalletTrade.transaction_hash == tx_hash)
                ).scalar_one_or_none()
                if existing:
                    continue

                condition_id = trade_data.get("conditionId") or trade_data.get("condition_id")
                market_id = None
                if condition_id:
                    market = session.execute(
                        select(Market).where(Market.condition_id == condition_id)
                    ).scalar_one_or_none()
                    if market:
                        market_id = market.id

                ts = parse_iso(trade_data.get("timestamp") or trade_data.get("createdAt"))
                if ts is None:
                    ts = utcnow()

                side = trade_data.get("side") or trade_data.get("type") or "unknown"
                outcome = trade_data.get("outcome") or trade_data.get("title") or None
                price = None
                size = None
                try:
                    price = float(trade_data.get("price", 0))
                except (ValueError, TypeError):
                    pass
                try:
                    size = float(trade_data.get("size") or trade_data.get("amount", 0))
                except (ValueError, TypeError):
                    pass

                wt = WalletTrade(
                    wallet_id=wallet.id,
                    market_id=market_id,
                    timestamp=ts,
                    side=side,
                    outcome=outcome,
                    price=price,
                    size=size,
                    transaction_hash=tx_hash,
                    raw_json=json.dumps(trade_data, default=str)[:4096],
                )
                session.add(wt)
                stored += 1

            if trades:
                timestamps = [parse_iso(t.get("timestamp") or t.get("createdAt")) for t in trades]
                timestamps = [t for t in timestamps if t is not None]
                if timestamps:
                    earliest = min(timestamps)
                    latest = max(timestamps)
                    if w.first_trade_at is None or earliest < w.first_trade_at:
                        w.first_trade_at = earliest
                    if w.last_trade_at is None or latest > w.last_trade_at:
                        w.last_trade_at = latest

        logger.info("Ingested %d new trades for wallet %s", stored, wallet.normalized_wallet[:12])
        return stored

    async def ingest_all_active_wallets(self) -> int:
        """Ingest trades for all active wallets."""
        from app.services.wallet_registry_service import WalletRegistryService
        wallets = WalletRegistryService.get_active_wallets()
        total = 0
        for w in wallets:
            try:
                count = await self.ingest_wallet_trades(w)
                total += count
            except Exception as exc:
                logger.error("Failed to ingest trades for %s: %s", w.normalized_wallet[:12], exc)
        logger.info("Trade ingest complete: %d new trades across %d wallets", total, len(wallets))
        return total
