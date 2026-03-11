"""Main application window with tabbed interface."""
from __future__ import annotations

import asyncio
import logging
from typing import Callable, Coroutine

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal as QSignal, Slot
from PySide6.QtWidgets import (
    QLabel, QMainWindow, QStatusBar, QTabWidget, QVBoxLayout, QWidget,
)

from app.config.settings import get_settings
from app.ui.dashboard_tab import DashboardTab
from app.ui.logs_tab import LogsTab
from app.ui.markets_tab import MarketsTab
from app.ui.positions_tab import PositionsTab
from app.ui.settings_tab import SettingsTab
from app.ui.signals_tab import SignalsTab
from app.ui.styles import DARK_STYLESHEET
from app.ui.wallets_tab import WalletsTab

logger = logging.getLogger(__name__)


class AsyncSignals(QObject):
    """Signals for async task completion."""
    finished = QSignal()
    error = QSignal(str)


class AsyncTask(QRunnable):
    """Runs an async coroutine in a thread pool."""

    def __init__(self, coro: Coroutine):
        super().__init__()
        self.coro = coro
        self.signals = AsyncSignals()

    @Slot()
    def run(self):
        try:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            try:
                loop.run_until_complete(self.coro)
            finally:
                loop.close()
            self.signals.finished.emit()
        except Exception as exc:
            logger.error("Async task failed: %s", exc)
            self.signals.error.emit(str(exc))


class MainWindow(QMainWindow):
    """Primary application window."""

    def __init__(self):
        super().__init__()
        self._thread_pool = QThreadPool()
        self._thread_pool.setMaxThreadCount(4)
        self._setup_window()
        self._setup_tabs()
        self._setup_statusbar()

    def _setup_window(self):
        settings = get_settings()
        mode = settings.app_mode.upper()
        self.setWindowTitle(f"Wallet Basket Signal Bot [{mode}]")
        self.setMinimumSize(1200, 800)
        self.resize(1400, 900)
        self.setStyleSheet(DARK_STYLESHEET)

    def _setup_tabs(self):
        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)

        settings = get_settings()
        if settings.app_mode == "live":
            banner = QLabel("WARNING: LIVE TRADING MODE ACTIVE — Real funds at risk")
            banner.setObjectName("warningBanner")
            banner.setAlignment(1)
            layout.addWidget(banner)

        self._tabs = QTabWidget()

        self._dashboard = DashboardTab()
        self._tabs.addTab(self._dashboard, "Dashboard")

        self._markets = MarketsTab(async_runner=self.run_async)
        self._tabs.addTab(self._markets, "Markets")

        self._wallets = WalletsTab(async_runner=self.run_async)
        self._tabs.addTab(self._wallets, "Wallets")

        self._signals = SignalsTab()
        self._tabs.addTab(self._signals, "Signals")

        self._positions = PositionsTab(async_runner=self.run_async)
        self._tabs.addTab(self._positions, "Positions")

        self._logs = LogsTab()
        self._tabs.addTab(self._logs, "Logs")

        self._settings = SettingsTab(async_runner=self.run_async)
        self._tabs.addTab(self._settings, "Settings")

        layout.addWidget(self._tabs)

    def _setup_statusbar(self):
        self._statusbar = QStatusBar()
        self.setStatusBar(self._statusbar)

        settings = get_settings()
        self._mode_label = QLabel(f"Mode: {settings.app_mode.upper()}")
        self._statusbar.addPermanentWidget(self._mode_label)

        self._ws_label = QLabel(f"WS: {'ON' if settings.ws_enabled else 'OFF'}")
        self._statusbar.addPermanentWidget(self._ws_label)

        self._db_label = QLabel(f"DB: {settings.db_path.name}")
        self._statusbar.addPermanentWidget(self._db_label)

    def run_async(self, coro: Coroutine, on_done: Callable | None = None):
        """Run an async coroutine in the thread pool, optionally calling on_done when complete."""
        task = AsyncTask(coro)
        if on_done:
            task.signals.finished.connect(on_done)
        task.signals.error.connect(lambda msg: logger.error("Async error: %s", msg))
        self._thread_pool.start(task)

    def refresh_all(self):
        """Force refresh all tabs."""
        self._dashboard.refresh()
        self._markets.refresh_table()
        self._wallets.refresh_table()
        self._signals.refresh_table()
        self._positions.refresh_table()

    def closeEvent(self, event):
        logger.info("Application closing")
        self._thread_pool.waitForDone(3000)
        event.accept()
