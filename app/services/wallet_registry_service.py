"""Service for managing the wallet registry (manual + auto-discovered wallets)."""
from __future__ import annotations

import csv
import io
import logging
from pathlib import Path

from sqlalchemy import select, func

from app.db.engine import get_db
from app.db.models import BasketMembership, Wallet
from app.utils.time_utils import utcnow

logger = logging.getLogger(__name__)


class WalletRegistryService:
    """Manages the wallet registry with manual and auto-discovered wallets."""

    @staticmethod
    def normalize_address(addr: str) -> str:
        return addr.strip().lower()

    # ------------------------------------------------------------------ #
    # Manual wallet add (creates wallet + manual BasketMembership)
    # ------------------------------------------------------------------ #

    def add_wallet(
        self,
        wallet_address: str,
        basket_topic: str | None = None,
        notes: str | None = None,
    ) -> Wallet | None:
        """Add a wallet manually. Creates a 'manual' BasketMembership if topic given."""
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
                    self._ensure_membership(session, existing.id, basket_topic, source="manual")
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
                auto_discovered=False,
                discovery_source="manual",
                notes=notes,
            )
            session.add(wallet)
            session.flush()

            if basket_topic:
                self._ensure_membership(session, wallet.id, basket_topic, source="manual")

            session.expunge(wallet)
            logger.info("Manually added wallet %s to basket '%s'", normalized[:12], basket_topic or "unassigned")
            return wallet

    # ------------------------------------------------------------------ #
    # Auto-discovered wallet upsert
    # ------------------------------------------------------------------ #

    def upsert_discovered_wallet(
        self,
        wallet_address: str,
        topic: str,
        source_market_id: int | None = None,
    ) -> int | None:
        """
        Upsert an auto-discovered wallet and create a candidate BasketMembership.
        Returns the wallet ID, or None if the address is empty.
        """
        normalized = self.normalize_address(wallet_address)
        if not normalized:
            return None

        with get_db() as session:
            existing = session.execute(
                select(Wallet).where(Wallet.normalized_wallet == normalized)
            ).scalar_one_or_none()

            if existing:
                wallet_id = existing.id
            else:
                wallet = Wallet(
                    wallet_address=wallet_address,
                    normalized_wallet=normalized,
                    first_seen_at=utcnow(),
                    is_active=True,
                    is_bot_suspect=False,
                    auto_discovered=True,
                    discovery_source=f"market:{source_market_id}" if source_market_id else "auto",
                )
                session.add(wallet)
                session.flush()
                wallet_id = wallet.id

            mbr = session.execute(
                select(BasketMembership).where(
                    BasketMembership.wallet_id == wallet_id,
                    BasketMembership.topic == topic,
                )
            ).scalar_one_or_none()

            if not mbr:
                mbr = BasketMembership(
                    wallet_id=wallet_id,
                    topic=topic,
                    status="candidate",
                    source="auto",
                    source_market_id=source_market_id,
                    discovered_at=utcnow(),
                )
                session.add(mbr)

        return wallet_id

    # ------------------------------------------------------------------ #
    # CSV import
    # ------------------------------------------------------------------ #

    def import_from_csv(self, file_path: str | Path) -> int:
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

    # ------------------------------------------------------------------ #
    # Queries
    # ------------------------------------------------------------------ #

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
    def get_accepted_wallet_ids(topic: str) -> list[int]:
        """Return wallet IDs with accepted or manual membership in a topic."""
        with get_db() as session:
            rows = session.execute(
                select(BasketMembership.wallet_id).where(
                    BasketMembership.topic == topic,
                    BasketMembership.status.in_(["accepted", "manual"]),
                )
            ).scalars().all()
            return list(rows)

    @staticmethod
    def get_memberships_for_topic(topic: str) -> list[BasketMembership]:
        with get_db() as session:
            result = session.execute(
                select(BasketMembership).where(BasketMembership.topic == topic)
                .order_by(BasketMembership.status, BasketMembership.membership_score.desc())
            ).scalars().all()
            session.expunge_all()
            return list(result)

    @staticmethod
    def get_memberships_for_wallet(wallet_id: int) -> list[BasketMembership]:
        with get_db() as session:
            result = session.execute(
                select(BasketMembership).where(BasketMembership.wallet_id == wallet_id)
            ).scalars().all()
            session.expunge_all()
            return list(result)

    # ------------------------------------------------------------------ #
    # Updates
    # ------------------------------------------------------------------ #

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

    # ------------------------------------------------------------------ #
    # Internal helpers
    # ------------------------------------------------------------------ #

    @staticmethod
    def _ensure_membership(session, wallet_id: int, topic: str, source: str = "manual") -> None:
        """Create or upgrade a BasketMembership row for a manually added wallet."""
        mbr = session.execute(
            select(BasketMembership).where(
                BasketMembership.wallet_id == wallet_id,
                BasketMembership.topic == topic,
            )
        ).scalar_one_or_none()

        now = utcnow()
        if mbr:
            if mbr.status not in ("accepted", "manual"):
                mbr.status = "manual"
                mbr.source = source
                mbr.accepted_at = now
        else:
            session.add(BasketMembership(
                wallet_id=wallet_id,
                topic=topic,
                status="manual",
                source=source,
                discovered_at=now,
                accepted_at=now,
            ))
