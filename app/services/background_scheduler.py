"""Background scheduler that runs async services on timed intervals."""
from __future__ import annotations

import asyncio
import logging

from app.config.settings import get_settings
from app.services.bot_filter_service import BotFilterService
from app.services.cluster_detection_service import ClusterDetectionService
from app.services.live_execution_service import LiveExecutionService
from app.services.live_helpers import (
    check_live_readiness, reconcile_open_orders, reconcile_positions,
)
from app.services.market_discovery_service import MarketDiscoveryService
from app.services.paper_execution_service import ExecutionInterface, PaperExecutionService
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
        self._live_exec = LiveExecutionService()
        self._price_svc = PriceService()
        self._bot_svc = BotFilterService()
        self._telemetry = get_telemetry()

    def _get_executor(self) -> ExecutionInterface:
        """Return the active execution adapter based on current settings."""
        settings = get_settings()
        if settings.is_live and self._live_exec.is_armed:
            return self._live_exec
        return self._paper_exec

    async def start(self) -> None:
        """Launch all background loops."""
        self._running = True
        logger.info("Background scheduler starting")

        settings = get_settings()
        if settings.is_live:
            await self._arm_live_executor()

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
        """Cancel all background tasks and shut down live executor if armed."""
        self._running = False

        if self._live_exec.is_armed:
            try:
                await self._live_exec.shutdown()
            except Exception as exc:
                logger.error("Live executor shutdown error: %s", exc)

        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        logger.info("Background scheduler stopped")

    async def _arm_live_executor(self) -> None:
        """Validate live credentials and arm the executor, falling back safely."""
        result = check_live_readiness()

        for w in result.warnings:
            logger.warning("Live readiness warning: %s", w)

        if not result.ready:
            for e in result.errors:
                logger.error("Live readiness error: %s", e)
            logger.error(
                "LIVE MODE REQUESTED but readiness checks failed — "
                "falling back to safe no-trade state"
            )
            settings = get_settings()
            settings.kill_switch_active = True
            return

        ok, msg = self._live_exec.arm()
        if not ok:
            logger.error("Failed to arm live executor: %s — activating kill switch", msg)
            settings = get_settings()
            settings.kill_switch_active = True
            return

        from app.providers.clob_client import get_authenticated_clob_client
        auth = get_authenticated_clob_client()
        reconcile_open_orders(auth)
        reconcile_positions()

        logger.warning("LIVE EXECUTION ARMED AND RECONCILED")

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
        """Periodically evaluate markets for signals and execute via active adapter."""
        await asyncio.sleep(30)
        while self._running:
            try:
                signals = await self._signal_svc.evaluate_all_markets()
                executor = self._get_executor()
                mode = "LIVE" if executor is self._live_exec else "PAPER"
                for sig in signals:
                    try:
                        await executor.place_order(sig)
                    except Exception as exc:
                        logger.error("%s execution failed for signal %s: %s", mode, sig.id, exc)
            except asyncio.CancelledError:
                return
            except Exception as exc:
                logger.error("Signal evaluation loop error: %s", exc)
            await asyncio.sleep(30)

    async def _exit_check_loop(self) -> None:
        """Periodically check positions for exit conditions."""
        await asyncio.sleep(15)
        while self._running:
            try:
                paper_closed = await self._paper_exec.check_exits()
                if paper_closed:
                    logger.info("Closed %d paper positions", paper_closed)

                if self._live_exec.is_armed:
                    live_closed = await self._live_exec.check_exits()
                    if live_closed:
                        logger.info("Closed %d live positions", live_closed)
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
