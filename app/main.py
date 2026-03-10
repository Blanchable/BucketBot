"""Wallet Basket Signal Bot - Application entry point."""
from __future__ import annotations

import asyncio
import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from PySide6.QtCore import QRunnable, QThreadPool, Slot
from PySide6.QtWidgets import QApplication

from app.config.settings import get_settings, PROJECT_ROOT
from app.db.engine import init_db
from app.services.background_scheduler import BackgroundScheduler
from app.services.telemetry_service import DbLogHandler, get_telemetry
from app.ui.main_window import MainWindow


def setup_logging() -> None:
    """Configure application logging with console, file, and telemetry handlers."""
    settings = get_settings()
    log_level = getattr(logging, settings.log_level.upper(), logging.INFO)

    root_logger = logging.getLogger()
    root_logger.setLevel(log_level)

    for h in root_logger.handlers[:]:
        root_logger.removeHandler(h)

    fmt = logging.Formatter(
        "%(asctime)s [%(levelname)-8s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    console = logging.StreamHandler(sys.stdout)
    console.setLevel(log_level)
    console.setFormatter(fmt)
    root_logger.addHandler(console)

    log_dir = settings.log_dir
    file_handler = RotatingFileHandler(
        log_dir / "wallet_basket_bot.log",
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    file_handler.setLevel(log_level)
    file_handler.setFormatter(fmt)
    root_logger.addHandler(file_handler)

    telemetry = get_telemetry()
    db_handler = DbLogHandler(telemetry)
    db_handler.setLevel(log_level)
    db_handler.setFormatter(fmt)
    root_logger.addHandler(db_handler)


class BackgroundRunner(QRunnable):
    """Runs the async background scheduler in a thread."""

    def __init__(self):
        super().__init__()
        self.scheduler = BackgroundScheduler()
        self._loop: asyncio.AbstractEventLoop | None = None

    @Slot()
    def run(self):
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_until_complete(self.scheduler.start())
            self._loop.run_forever()
        except Exception as exc:
            logging.getLogger(__name__).error("Background runner error: %s", exc)
        finally:
            self._loop.close()

    def stop(self):
        if self._loop and self._loop.is_running():
            asyncio.run_coroutine_threadsafe(self.scheduler.stop(), self._loop)
            self._loop.call_soon_threadsafe(self._loop.stop)


def main() -> int:
    """Application main entry point."""
    (PROJECT_ROOT / "data").mkdir(exist_ok=True)
    (PROJECT_ROOT / "logs").mkdir(exist_ok=True)
    (PROJECT_ROOT / "exports").mkdir(exist_ok=True)

    setup_logging()
    logger = logging.getLogger(__name__)

    settings = get_settings()
    logger.info("=" * 60)
    logger.info("Wallet Basket Signal Bot starting")
    logger.info("Mode: %s", settings.app_mode.upper())
    logger.info("Topics: %s", settings.topic_list)
    logger.info("Database: %s", settings.db_path)
    logger.info("=" * 60)

    init_db()

    app = QApplication(sys.argv)
    app.setApplicationName("Wallet Basket Signal Bot")

    window = MainWindow()
    window.show()

    thread_pool = QThreadPool.globalInstance()
    bg_runner = BackgroundRunner()
    thread_pool.start(bg_runner)

    logger.info("GUI and background services started")

    exit_code = app.exec()

    logger.info("Shutting down...")
    bg_runner.stop()
    thread_pool.waitForDone(5000)

    telemetry = get_telemetry()
    telemetry.flush_to_db()

    logger.info("Wallet Basket Signal Bot stopped")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
