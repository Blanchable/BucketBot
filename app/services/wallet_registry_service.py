"""Service for managing the wallet registry."""
from __future__ import annotations

import csv
import io
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select, func

from app.db.engine import get_db
from app.db.models import Wallet
from app.utils.time_utils import utcnow

logger = logging.getLogger(__name__)


class WalletRegistryService:
    """Manages the curated wallet registry."""

    @staticmethod
    def normalize_address(addr: str) -> str:
        return addr.strip().lower()

    def add_wallet(
        self,
        wallet_address: str,
        basket_topic: str | None = None,
        notes: str | None = None,
    ) -> Wallet | None:
        """Add a single wallet to the registry."""
        normalized = self.normalize_address(wallet_address)
        if not normalized:
            return None

        with get_db() as session:
            existing = session.execute(
                select(Wallet).where(Wallet.normalized_wallet == normalized)
            ).scalar_one_or_none()

            if existing:
                if basket_topic:
                    existing.basket_topic = basket_topic
                if notes:
                    existing.notes = notes
                session.expunge(existing)
                return existing

            wallet = Wallet(
                wallet_address=wallet_address,
                normalized_wallet=normalized,
                first_seen_at=utcnow(),
                basket_topic=basket_topic,
                is_active=True,
                is_bot_suspect=False,
                notes=notes,
            )
            session.add(wallet)
            session.flush()
            session.expunge(wallet)
            logger.info("Added wallet %s to basket '%s'", normalized[:12], basket_topic or "unassigned")
            return wallet

    def import_from_csv(self, file_path: str | Path) -> int:
        """Import wallets from a CSV file. Expected columns: address, topic, notes."""
        path = Path(file_path)
        if not path.exists():
            logger.error("CSV file not found: %s", path)
            return 0

        count = 0
        with open(path, "r", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            for row in reader:
                addr = row.get("address") or row.get("wallet_address") or row.get("wallet") or ""
                topic = row.get("topic") or row.get("basket_topic") or None
                notes = row.get("notes") or None
                if addr.strip():
                    result = self.add_wallet(addr.strip(), basket_topic=topic, notes=notes)
                    if result:
                        count += 1

        logger.info("Imported %d wallets from %s", count, path.name)
        return count

    def import_from_csv_text(self, csv_text: str) -> int:
        """Import wallets from CSV string content."""
        count = 0
        reader = csv.DictReader(io.StringIO(csv_text))
        for row in reader:
            addr = row.get("address") or row.get("wallet_address") or row.get("wallet") or ""
            topic = row.get("topic") or row.get("basket_topic") or None
            notes = row.get("notes") or None
            if addr.strip():
                result = self.add_wallet(addr.strip(), basket_topic=topic, notes=notes)
                if result:
                    count += 1
        return count

    @staticmethod
    def get_all_wallets() -> list[Wallet]:
        with get_db() as session:
            result = session.execute(select(Wallet).order_by(Wallet.first_seen_at.desc())).scalars().all()
            session.expunge_all()
            return list(result)

    @staticmethod
    def get_active_wallets(topic: str | None = None) -> list[Wallet]:
        with get_db() as session:
            q = select(Wallet).where(Wallet.is_active == True, Wallet.is_bot_suspect == False)
            if topic:
                q = q.where(Wallet.basket_topic == topic)
            result = session.execute(q).scalars().all()
            session.expunge_all()
            return list(result)

    @staticmethod
    def update_wallet(wallet_id: int, **kwargs) -> None:
        with get_db() as session:
            wallet = session.get(Wallet, wallet_id)
            if wallet:
                for k, v in kwargs.items():
                    if hasattr(wallet, k):
                        setattr(wallet, k, v)

    @staticmethod
    def toggle_active(wallet_id: int) -> bool:
        with get_db() as session:
            wallet = session.get(Wallet, wallet_id)
            if wallet:
                wallet.is_active = not wallet.is_active
                return wallet.is_active
            return False

    @staticmethod
    def toggle_bot_suspect(wallet_id: int) -> bool:
        with get_db() as session:
            wallet = session.get(Wallet, wallet_id)
            if wallet:
                wallet.is_bot_suspect = not wallet.is_bot_suspect
                return wallet.is_bot_suspect
            return False

    @staticmethod
    def set_cluster_id(wallet_id: int, cluster_id: str | None) -> None:
        with get_db() as session:
            wallet = session.get(Wallet, wallet_id)
            if wallet:
                wallet.cluster_id = cluster_id

    @staticmethod
    def wallet_count() -> int:
        with get_db() as session:
            return session.execute(select(func.count(Wallet.id))).scalar() or 0
