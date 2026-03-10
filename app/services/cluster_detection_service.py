"""Heuristic cluster detection for copycat wallet suppression."""
from __future__ import annotations

import logging
from collections import defaultdict
from datetime import timedelta

from sqlalchemy import select

from app.db.engine import get_db
from app.db.models import Wallet, WalletTrade
from app.utils.time_utils import utcnow

logger = logging.getLogger(__name__)

MAX_TIME_GAP_SECONDS = 120
MAX_PRICE_DIFF = 0.03
MIN_CO_OCCURRENCES = 3


class ClusterDetectionService:
    """Detects groups of wallets that appear to be copies of each other."""

    def detect_clusters(self, topic: str | None = None) -> dict[str, list[int]]:
        """
        Run heuristic cluster detection across wallets.
        Returns mapping of cluster_id -> list of wallet_ids.
        """
        from app.services.wallet_registry_service import WalletRegistryService

        wallets = WalletRegistryService.get_active_wallets(topic=topic)
        if len(wallets) < 2:
            return {}

        wallet_ids = [w.id for w in wallets]

        with get_db() as session:
            cutoff = utcnow() - timedelta(days=30)
            trades = session.execute(
                select(WalletTrade).where(
                    WalletTrade.wallet_id.in_(wallet_ids),
                    WalletTrade.timestamp >= cutoff,
                    WalletTrade.market_id.isnot(None),
                ).order_by(WalletTrade.timestamp)
            ).scalars().all()

            market_trades: dict[int, list[WalletTrade]] = defaultdict(list)
            for t in trades:
                if t.market_id:
                    market_trades[t.market_id].append(t)

            pair_scores: dict[tuple[int, int], int] = defaultdict(int)

            for market_id, mtrades in market_trades.items():
                for i, t1 in enumerate(mtrades):
                    for j in range(i + 1, len(mtrades)):
                        t2 = mtrades[j]
                        if t1.wallet_id == t2.wallet_id:
                            continue

                        time_diff = abs((t1.timestamp - t2.timestamp).total_seconds())
                        if time_diff > MAX_TIME_GAP_SECONDS:
                            continue

                        if t1.outcome and t2.outcome and t1.outcome != t2.outcome:
                            continue

                        price_diff = abs((t1.price or 0) - (t2.price or 0))
                        if price_diff > MAX_PRICE_DIFF:
                            continue

                        pair = (min(t1.wallet_id, t2.wallet_id), max(t1.wallet_id, t2.wallet_id))
                        pair_scores[pair] += 1

            clusters: dict[str, list[int]] = {}
            assigned: set[int] = set()
            cluster_idx = 0

            sorted_pairs = sorted(pair_scores.items(), key=lambda x: -x[1])

            for (w1, w2), score in sorted_pairs:
                if score < MIN_CO_OCCURRENCES:
                    break

                c1 = None
                c2 = None
                for cid, members in clusters.items():
                    if w1 in members:
                        c1 = cid
                    if w2 in members:
                        c2 = cid

                if c1 and c2 and c1 != c2:
                    clusters[c1].extend(clusters[c2])
                    del clusters[c2]
                elif c1:
                    if w2 not in clusters[c1]:
                        clusters[c1].append(w2)
                elif c2:
                    if w1 not in clusters[c2]:
                        clusters[c2].append(w1)
                else:
                    cluster_idx += 1
                    cid = f"cluster_{cluster_idx:03d}"
                    clusters[cid] = [w1, w2]

        self._persist_clusters(clusters)
        logger.info("Detected %d clusters across %d wallets", len(clusters), sum(len(v) for v in clusters.values()))
        return clusters

    def _persist_clusters(self, clusters: dict[str, list[int]]) -> None:
        """Store cluster assignments back to wallet records."""
        with get_db() as session:
            session.execute(
                Wallet.__table__.update().values(cluster_id=None)
            )

            for cluster_id, wallet_ids in clusters.items():
                for wid in wallet_ids:
                    w = session.get(Wallet, wid)
                    if w:
                        w.cluster_id = cluster_id

    @staticmethod
    def get_independent_count(wallet_ids: list[int]) -> tuple[int, int]:
        """
        Given a list of wallet IDs, count independent votes (cluster-adjusted).
        Returns (independent_count, cluster_adjustment_count).
        """
        with get_db() as session:
            wallets = session.execute(
                select(Wallet).where(Wallet.id.in_(wallet_ids))
            ).scalars().all()

            seen_clusters: set[str] = set()
            independent = 0
            adjustments = 0

            for w in wallets:
                if w.cluster_id:
                    if w.cluster_id in seen_clusters:
                        adjustments += 1
                        continue
                    seen_clusters.add(w.cluster_id)
                independent += 1

            return independent, adjustments
