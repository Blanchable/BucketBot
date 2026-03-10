"""Markets tab - displays tracked markets with status information."""
from __future__ import annotations

import asyncio
import logging

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QHeaderView, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget, QLabel,
)

from app.config.settings import get_settings
from app.services.market_discovery_service import MarketDiscoveryService
from app.utils.formatting import fmt_price, fmt_int
from app.utils.time_utils import fmt_ts, fmt_age

logger = logging.getLogger(__name__)


class MarketsTab(QWidget):
    """Tab displaying tracked Polymarket markets."""

    def __init__(self, async_runner=None, parent=None):
        super().__init__(parent)
        self._async_runner = async_runner
        self._setup_ui()
        self._refresh_timer = QTimer(self)
        self._refresh_timer.timeout.connect(self.refresh_table)
        self._refresh_timer.start(15000)

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)

        toolbar = QHBoxLayout()

        self._topic_filter = QComboBox()
        self._topic_filter.addItem("All Topics", "")
        for topic in ["politics", "geopolitics", "macro", "crypto", "sports", "custom"]:
            self._topic_filter.addItem(topic.capitalize(), topic)
        self._topic_filter.currentIndexChanged.connect(self.refresh_table)
        toolbar.addWidget(QLabel("Topic:"))
        toolbar.addWidget(self._topic_filter)

        toolbar.addStretch()

        self._refresh_btn = QPushButton("Refresh Markets")
        self._refresh_btn.clicked.connect(self._on_refresh_click)
        toolbar.addWidget(self._refresh_btn)

        self._discover_btn = QPushButton("Discover New Markets")
        self._discover_btn.clicked.connect(self._on_discover_click)
        toolbar.addWidget(self._discover_btn)

        self._count_label = QLabel("0 markets")
        toolbar.addWidget(self._count_label)

        layout.addLayout(toolbar)

        self._table = QTableWidget()
        self._table.setColumnCount(8)
        self._table.setHorizontalHeaderLabels([
            "Topic", "Title", "Yes Ask", "No Ask", "Spread",
            "Basket Size", "Last Signal", "Status",
        ])
        self._table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._table.setAlternatingRowColors(True)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSortingEnabled(True)
        layout.addWidget(self._table)

    def refresh_table(self):
        try:
            topic = self._topic_filter.currentData()
            if topic:
                markets = MarketDiscoveryService.get_active_markets(topic=topic)
            else:
                markets = MarketDiscoveryService.get_all_markets()

            self._count_label.setText(f"{len(markets)} markets")
            self._table.setSortingEnabled(False)
            self._table.setRowCount(len(markets))

            for i, m in enumerate(markets):
                self._table.setItem(i, 0, QTableWidgetItem(m.topic or "—"))
                title_item = QTableWidgetItem(m.title or "—")
                title_item.setToolTip(m.title)
                self._table.setItem(i, 1, title_item)
                self._table.setItem(i, 2, QTableWidgetItem("—"))
                self._table.setItem(i, 3, QTableWidgetItem("—"))
                self._table.setItem(i, 4, QTableWidgetItem("—"))
                self._table.setItem(i, 5, QTableWidgetItem("—"))
                self._table.setItem(i, 6, QTableWidgetItem(fmt_ts(m.last_seen_at)))
                status = "Active" if m.active and not m.closed else ("Closed" if m.closed else "Inactive")
                self._table.setItem(i, 7, QTableWidgetItem(status))

            self._table.setSortingEnabled(True)
        except Exception as exc:
            logger.error("Markets table refresh failed: %s", exc)

    def _on_refresh_click(self):
        self.refresh_table()

    def _on_discover_click(self):
        if self._async_runner:
            self._discover_btn.setEnabled(False)
            self._discover_btn.setText("Discovering...")

            async def _discover():
                svc = MarketDiscoveryService()
                await svc.discover_markets()

            self._async_runner(_discover(), self._on_discover_done)

    def _on_discover_done(self):
        self._discover_btn.setEnabled(True)
        self._discover_btn.setText("Discover New Markets")
        self.refresh_table()
