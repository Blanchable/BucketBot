"""Logs tab - live log viewer with level filtering."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Slot
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton,
    QVBoxLayout, QWidget,
)

from app.services.telemetry_service import get_telemetry
from app.utils.time_utils import fmt_ts


class LogsTab(QWidget):
    """Live log viewer tab."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._telemetry = get_telemetry()
        self._setup_ui()

        self._refresh_timer = QTimer(self)
        self._refresh_timer.timeout.connect(self._refresh_logs)
        self._refresh_timer.start(2000)

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)

        toolbar = QHBoxLayout()
        toolbar.addWidget(QLabel("Log Level:"))

        self._level_filter = QComboBox()
        self._level_filter.addItems(["ALL", "INFO", "WARNING", "ERROR"])
        self._level_filter.currentIndexChanged.connect(self._refresh_logs)
        toolbar.addWidget(self._level_filter)

        toolbar.addStretch()

        clear_btn = QPushButton("Clear")
        clear_btn.clicked.connect(self._clear_logs)
        toolbar.addWidget(clear_btn)

        layout.addLayout(toolbar)

        self._log_view = QPlainTextEdit()
        self._log_view.setReadOnly(True)
        self._log_view.setMaximumBlockCount(2000)
        self._log_view.setStyleSheet("""
            QPlainTextEdit {
                font-family: "Consolas", "Courier New", monospace;
                font-size: 12px;
                background-color: #0d0d1a;
                color: #c0c0d0;
                border: 1px solid #2a2a4e;
            }
        """)
        layout.addWidget(self._log_view)

    def _refresh_logs(self):
        level = self._level_filter.currentText()
        level_filter = None if level == "ALL" else level

        entries = self._telemetry.get_recent(limit=500, level=level_filter)

        lines = []
        for e in entries:
            ts = fmt_ts(e["timestamp"], "%H:%M:%S")
            lvl = e["level"]
            mod = e["module"]
            msg = e["message"]
            lines.append(f"[{ts}] {lvl:8s} {mod}: {msg}")

        self._log_view.setPlainText("\n".join(lines))

        scrollbar = self._log_view.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def _clear_logs(self):
        self._log_view.clear()
