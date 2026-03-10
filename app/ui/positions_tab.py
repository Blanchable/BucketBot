"""Positions tab - displays paper trading positions."""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QHBoxLayout, QHeaderView, QLabel, QPushButton, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from app.services.paper_execution_service import PaperExecutionService
from app.utils.formatting import fmt_price, fmt_usd
from app.utils.time_utils import fmt_ts

logger = logging.getLogger(__name__)


class PositionsTab(QWidget):
    """Tab displaying paper trading positions."""

    def __init__(self, async_runner=None, parent=None):
        super().__init__(parent)
        self._async_runner = async_runner
        self._exec_svc = PaperExecutionService()
        self._setup_ui()
        self._refresh_timer = QTimer(self)
        self._refresh_timer.timeout.connect(self.refresh_table)
        self._refresh_timer.start(5000)

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)

        toolbar = QHBoxLayout()
        toolbar.addWidget(QLabel("Paper Positions"))
        toolbar.addStretch()

        refresh_btn = QPushButton("Refresh")
        refresh_btn.clicked.connect(self.refresh_table)
        toolbar.addWidget(refresh_btn)

        self._count_label = QLabel("")
        toolbar.addWidget(self._count_label)

        layout.addLayout(toolbar)

        self._table = QTableWidget()
        self._table.setColumnCount(9)
        self._table.setHorizontalHeaderLabels([
            "ID", "Market ID", "Direction", "Entry", "Exit",
            "Size", "PnL", "Status", "Actions",
        ])
        self._table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self._table.setAlternatingRowColors(True)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self._table)

    def refresh_table(self):
        try:
            positions = PaperExecutionService.get_all_positions(limit=100)
            self._count_label.setText(f"{len(positions)} positions")

            self._table.setRowCount(len(positions))

            for i, pos in enumerate(positions):
                self._table.setItem(i, 0, QTableWidgetItem(str(pos.id)))
                self._table.setItem(i, 1, QTableWidgetItem(str(pos.market_id)))
                self._table.setItem(i, 2, QTableWidgetItem(pos.direction or ""))
                self._table.setItem(i, 3, QTableWidgetItem(fmt_price(pos.entry_price)))
                self._table.setItem(i, 4, QTableWidgetItem(fmt_price(pos.exit_price)))
                self._table.setItem(i, 5, QTableWidgetItem(fmt_price(pos.size)))

                pnl_item = QTableWidgetItem(fmt_usd(pos.pnl))
                if pos.pnl is not None:
                    if pos.pnl > 0:
                        pnl_item.setForeground(Qt.GlobalColor.green)
                    elif pos.pnl < 0:
                        pnl_item.setForeground(Qt.GlobalColor.red)
                self._table.setItem(i, 6, pnl_item)

                status_item = QTableWidgetItem(pos.status or "")
                if pos.status == "open":
                    status_item.setForeground(Qt.GlobalColor.cyan)
                self._table.setItem(i, 7, status_item)

                if pos.status == "open":
                    close_btn = QPushButton("Close")
                    pos_id = pos.id
                    close_btn.clicked.connect(lambda checked, pid=pos_id: self._close_position(pid))
                    self._table.setCellWidget(i, 8, close_btn)
                else:
                    self._table.setItem(i, 8, QTableWidgetItem("—"))

        except Exception as exc:
            logger.error("Positions table refresh failed: %s", exc)

    def _close_position(self, position_id: int):
        if self._async_runner:
            async def _close():
                await self._exec_svc.close_position(position_id)
            self._async_runner(_close(), self.refresh_table)
