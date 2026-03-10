"""Background scheduler that runs async services on timed intervals."""
from __future__ import annotations

import asyncio
import logging

from app.config.settings import get_settings
from app.services.bot_filter_service import BotFilterService
from app.services.cluster_detection_service import ClusterDetectionService
from app.services.market_discovery_service import MarketDiscoveryService
from app.services.paper_execution_service import PaperExecutionService
from app.services.price_service import PriceService
from app.services.signal_engine_service import SignalEngineService
from app.services.telemetry_service import get_telemetry
from app.services.wallet_scoring_service import WalletScoringService
from app.services.wallet_trade_ingest_service import WalletTradeIngestService

logger = logging.getLogger(__name__)


class BackgroundScheduler:
    """Orchestrates background data fetching and processing loops."""

    def __init__(self):
        self._running = False
        self._tasks: list[asyncio.Task] = []
        self._market_svc = MarketDiscoveryService()
        self._trade_ingest_svc = WalletTradeIngestService()
        self._scoring_svc = WalletScoringService()
        self._cluster_svc = ClusterDetectionService()
        self._signal_svc = SignalEngineService()
        self._paper_exec = PaperExecutionService()
        self._price_svc = PriceService()
        self._bot_svc = BotFilterService()
        self._telemetry = get_telemetry()

    async def start(self) -> None:
        """Launch all background loops."""
        self._running = True
        logger.info("Background scheduler starting")

        self._tasks = [
            asyncio.create_task(self._market_loop()),
            asyncio.create_task(self._wallet_trade_loop()),
            asyncio.create_task(self._metric_loop()),
            asyncio.create_task(self._signal_loop()),
            asyncio.create_task(self._exit_check_loop()),
            asyncio.create_task(self._price_loop()),
            asyncio.create_task(self._telemetry_flush_loop()),
        ]

    async def stop(self) -> None:
        """Cancel all background tasks."""
        self._running = False
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        logger.info("Background scheduler stopped")

    async def _market_loop(self) -> None:
        """Periodically discover and refresh markets."""
        settings = get_settings()
        await asyncio.sleep(2)
        while self._running:
            try:
                await self._market_svc.discover_markets()
                await self._price_svc.refresh_all_active()
            except asyncio.CancelledError:
                return
            except Exception as exc:
                logger.error("Market refresh loop error: %s", exc)
            await asyncio.sleep(settings.market_refresh_seconds)

    async def _wallet_trade_loop(self) -> None:
        """Periodically ingest wallet trades."""
        settings = get_settings()
        await asyncio.sleep(10)
        while self._running:
            try:
                await self._trade_ingest_svc.ingest_all_active_wallets()
            except asyncio.CancelledError:
                return
            except Exception as exc:
                logger.error("Wallet trade ingest loop error: %s", exc)
            await asyncio.sleep(settings.wallet_refresh_seconds)

    async def _metric_loop(self) -> None:
        """Periodically recompute wallet metrics, bot flags, and clusters."""
        settings = get_settings()
        await asyncio.sleep(20)
        while self._running:
            try:
                self._scoring_svc.compute_all_wallets()
                self._bot_svc.scan_all_wallets()
                for topic in settings.topic_list:
                    self._cluster_svc.detect_clusters(topic=topic)
            except asyncio.CancelledError:
                return
            except Exception as exc:
                logger.error("Metric recalc loop error: %s", exc)
            await asyncio.sleep(settings.metric_recalc_seconds)

    async def _signal_loop(self) -> None:
        """Periodically evaluate markets for signals and paper-trade them."""
        await asyncio.sleep(30)
        while self._running:
            try:
                signals = await self._signal_svc.evaluate_all_markets()
                for sig in signals:
                    try:
                        await self._paper_exec.place_order(sig)
                    except Exception as exc:
                        logger.error("Paper execution failed for signal %s: %s", sig.id, exc)
            except asyncio.CancelledError:
                return
            except Exception as exc:
                logger.error("Signal evaluation loop error: %s", exc)
            await asyncio.sleep(30)

    async def _exit_check_loop(self) -> None:
        """Periodically check paper positions for exit conditions."""
        await asyncio.sleep(15)
        while self._running:
            try:
                closed = await self._paper_exec.check_exits()
                if closed:
                    logger.info("Closed %d paper positions", closed)
            except asyncio.CancelledError:
                return
            except Exception as exc:
                logger.error("Exit check loop error: %s", exc)
            await asyncio.sleep(15)

    async def _price_loop(self) -> None:
        """Periodically refresh market prices."""
        await asyncio.sleep(5)
        while self._running:
            try:
                await self._price_svc.refresh_all_active()
            except asyncio.CancelledError:
                return
            except Exception as exc:
                logger.error("Price refresh loop error: %s", exc)
            await asyncio.sleep(30)

    async def _telemetry_flush_loop(self) -> None:
        """Periodically flush telemetry to DB."""
        while self._running:
            try:
                self._telemetry.flush_to_db()
            except asyncio.CancelledError:
                return
            except Exception:
                pass
            await asyncio.sleep(60)
