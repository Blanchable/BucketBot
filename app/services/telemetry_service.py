"""Telemetry and app-log service for storing log entries in DB."""
from __future__ import annotations

import logging
from collections import deque
from datetime import datetime
from typing import Callable

from app.db.engine import get_db
from app.db.models import AppLog
from app.utils.time_utils import utcnow

logger = logging.getLogger(__name__)


class TelemetryService:
    """Stores and retrieves app-level log entries."""

    def __init__(self, max_buffer: int = 500):
        self._buffer: deque[dict] = deque(maxlen=max_buffer)
        self._listeners: list[Callable] = []

    def add_listener(self, callback: Callable[[dict], None]) -> None:
        self._listeners.append(callback)

    def remove_listener(self, callback: Callable) -> None:
        self._listeners = [cb for cb in self._listeners if cb is not callback]

    def log(self, level: str, module: str, message: str) -> None:
        entry = {
            "timestamp": utcnow(),
            "level": level.upper(),
            "module": module,
            "message": message,
        }
        self._buffer.append(entry)

        for cb in self._listeners:
            try:
                cb(entry)
            except Exception:
                pass

    def flush_to_db(self) -> int:
        """Write buffered logs to the database."""
        if not self._buffer:
            return 0

        entries = list(self._buffer)
        self._buffer.clear()

        try:
            with get_db() as session:
                for e in entries:
                    session.add(AppLog(
                        timestamp=e["timestamp"],
                        level=e["level"],
                        module=e["module"],
                        message=e["message"],
                    ))
            return len(entries)
        except Exception as exc:
            logger.error("Failed to flush logs to DB: %s", exc)
            return 0

    def get_recent(self, limit: int = 200, level: str | None = None) -> list[dict]:
        """Get recent log entries from buffer."""
        entries = list(self._buffer)
        if level:
            entries = [e for e in entries if e["level"] == level.upper()]
        return entries[-limit:]


class DbLogHandler(logging.Handler):
    """Logging handler that feeds into TelemetryService."""

    def __init__(self, telemetry: TelemetryService):
        super().__init__()
        self._telemetry = telemetry

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self._telemetry.log(record.levelname, record.name, self.format(record))
        except Exception:
            pass


_telemetry: TelemetryService | None = None


def get_telemetry() -> TelemetryService:
    global _telemetry
    if _telemetry is None:
        _telemetry = TelemetryService()
    return _telemetry
