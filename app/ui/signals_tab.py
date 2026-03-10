"""Signals tab - displays generated trading signals."""
from __future__ import annotations

import logging

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (
    QHBoxLayout, QHeaderView, QLabel, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from app.services.signal_engine_service import SignalEngineService
from app.utils.formatting import fmt_pct, fmt_price, fmt_int
from app.utils.time_utils import fmt_ts

logger = logging.getLogger(__name__)


class SignalsTab(QWidget):
    """Tab displaying trading signals."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._setup_ui()
        self._refresh_timer = QTimer(self)
        self._refresh_timer.timeout.connect(self.refresh_table)
        self._refresh_timer.start(5000)

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)

        toolbar = QHBoxLayout()
        toolbar.addWidget(QLabel("Trading Signals"))
        toolbar.addStretch()

        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self.refresh_table)
        toolbar.addWidget(refresh_btn)

        self._count_label = QLabel("")
        toolbar.addWidget(self._count_label)

        layout.addLayout(toolbar)

        self._table = QTableWidget()
        self._table.setColumnCount(11)
        self._table.setHorizontalHeaderLabels([
            "Time", "Market ID", "Topic", "Direction", "Confidence",
            "Basket %", "Wallets", "Price Band", "Cooked Δ",
            "Spread", "Status",
        ])
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self._table.setAlternatingRowColors(True)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSortingEnabled(True)
        layout.addWidget(self._table)

    def refresh_table(self):
        try:
            signals = SignalEngineService.get_recent_signals(limit=100)
            self._count_label.setText(f"{len(signals)} signals")

            self._table.setSortingEnabled(False)
            self._table.setRowCount(len(signals))

            for i, sig in enumerate(signals):
                self._table.setItem(i, 0, QTableWidgetItem(fmt_ts(sig.created_at)))
                self._table.setItem(i, 1, QTableWidgetItem(str(sig.market_id)))
                self._table.setItem(i, 2, QTableWidgetItem(sig.topic or ""))
                self._table.setItem(i, 3, QTableWidgetItem(sig.direction or ""))
                self._table.setItem(i, 4, QTableWidgetItem(fmt_pct(sig.confidence)))
                self._table.setItem(i, 5, QTableWidgetItem(fmt_pct(sig.basket_pct)))
                self._table.setItem(i, 6, QTableWidgetItem(fmt_int(sig.wallet_count)))
                self._table.setItem(i, 7, QTableWidgetItem(fmt_price(sig.price_band_width)))
                self._table.setItem(i, 8, QTableWidgetItem(fmt_price(sig.cooked_delta)))
                self._table.setItem(i, 9, QTableWidgetItem(fmt_price(sig.spread_at_trigger)))
                self._table.setItem(i, 10, QTableWidgetItem(sig.signal_status or ""))

            self._table.setSortingEnabled(True)
        except Exception as exc:
            logger.error("Signals table refresh failed: %s", exc)
