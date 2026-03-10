"""Wallets tab - manage wallet baskets."""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QPushButton, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget, QMessageBox, QCheckBox,
)

from app.services.wallet_registry_service import WalletRegistryService
from app.services.wallet_scoring_service import WalletScoringService
from app.utils.formatting import fmt_pct, fmt_int, truncate_address
from app.utils.time_utils import fmt_age

logger = logging.getLogger(__name__)


class AddWalletDialog(QDialog):
    """Dialog for adding a single wallet."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Add Wallet")
        self.setMinimumWidth(400)

        layout = QFormLayout(self)

        self.address_input = QLineEdit()
        self.address_input.setPlaceholderText("0x...")
        layout.addRow("Wallet Address:", self.address_input)

        self.topic_input = QComboBox()
        self.topic_input.addItems(["", "politics", "geopolitics", "macro", "crypto", "sports", "custom"])
        layout.addRow("Basket Topic:", self.topic_input)

        self.notes_input = QLineEdit()
        layout.addRow("Notes:", self.notes_input)

        btn_layout = QHBoxLayout()
        self.add_btn = QPushButton("Add")
        self.add_btn.clicked.connect(self.accept)
        self.cancel_btn = QPushButton("Cancel")
        self.cancel_btn.clicked.connect(self.reject)
        btn_layout.addWidget(self.add_btn)
        btn_layout.addWidget(self.cancel_btn)
        layout.addRow(btn_layout)


class WalletsTab(QWidget):
    """Tab for managing wallet baskets."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._svc = WalletRegistryService()
        self._scoring = WalletScoringService()
        self._setup_ui()
        self._refresh_timer = QTimer(self)
        self._refresh_timer.timeout.connect(self.refresh_table)
        self._refresh_timer.start(10000)

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)

        toolbar = QHBoxLayout()

        self._topic_filter = QComboBox()
        self._topic_filter.addItem("All Topics", "")
        for t in ["politics", "geopolitics", "macro", "crypto", "sports", "custom"]:
            self._topic_filter.addItem(t.capitalize(), t)
        self._topic_filter.currentIndexChanged.connect(self.refresh_table)
        toolbar.addWidget(QLabel("Topic:"))
        toolbar.addWidget(self._topic_filter)

        toolbar.addStretch()

        add_btn = QPushButton("Add Wallet")
        add_btn.clicked.connect(self._on_add_wallet)
        toolbar.addWidget(add_btn)

        import_btn = QPushButton("Import CSV")
        import_btn.clicked.connect(self._on_import_csv)
        toolbar.addWidget(import_btn)

        self._count_label = QLabel("0 wallets")
        toolbar.addWidget(self._count_label)

        layout.addLayout(toolbar)

        self._table = QTableWidget()
        self._table.setColumnCount(10)
        self._table.setHorizontalHeaderLabels([
            "Address", "Topic", "Age", "7d Score", "30d Score",
            "Entry Quality", "Bot?", "Cluster", "Active", "Actions",
        ])
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self._table.setAlternatingRowColors(True)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self._table)

    def refresh_table(self):
        try:
            topic = self._topic_filter.currentData()
            wallets = self._svc.get_all_wallets()
            if topic:
                wallets = [w for w in wallets if w.basket_topic == topic]

            self._count_label.setText(f"{len(wallets)} wallets")
            self._table.setRowCount(len(wallets))

            for i, w in enumerate(wallets):
                metric = self._scoring.get_latest_metric(w.id)

                self._table.setItem(i, 0, QTableWidgetItem(truncate_address(w.wallet_address)))
                self._table.setItem(i, 1, QTableWidgetItem(w.basket_topic or "—"))
                self._table.setItem(i, 2, QTableWidgetItem(fmt_age(w.first_seen_at)))

                score_7d = fmt_pct(metric.win_proxy_7d) if metric and metric.win_proxy_7d is not None else "—"
                score_30d = fmt_pct(metric.win_proxy_30d) if metric and metric.win_proxy_30d is not None else "—"
                eq = fmt_pct(metric.avg_entry_quality_7d) if metric and metric.avg_entry_quality_7d is not None else "—"

                self._table.setItem(i, 3, QTableWidgetItem(score_7d))
                self._table.setItem(i, 4, QTableWidgetItem(score_30d))
                self._table.setItem(i, 5, QTableWidgetItem(eq))

                bot_item = QTableWidgetItem("Yes" if w.is_bot_suspect else "No")
                if w.is_bot_suspect:
                    bot_item.setForeground(Qt.GlobalColor.red)
                self._table.setItem(i, 6, bot_item)

                self._table.setItem(i, 7, QTableWidgetItem(w.cluster_id or "—"))

                active_item = QTableWidgetItem("Yes" if w.is_active else "No")
                if not w.is_active:
                    active_item.setForeground(Qt.GlobalColor.gray)
                self._table.setItem(i, 8, active_item)

                actions_widget = QWidget()
                actions_layout = QHBoxLayout(actions_widget)
                actions_layout.setContentsMargins(2, 2, 2, 2)

                toggle_btn = QPushButton("Toggle")
                toggle_btn.setFixedWidth(60)
                wallet_id = w.id
                toggle_btn.clicked.connect(lambda checked, wid=wallet_id: self._toggle_wallet(wid))
                actions_layout.addWidget(toggle_btn)

                bot_btn = QPushButton("Bot")
                bot_btn.setFixedWidth(40)
                bot_btn.clicked.connect(lambda checked, wid=wallet_id: self._toggle_bot(wid))
                actions_layout.addWidget(bot_btn)

                self._table.setCellWidget(i, 9, actions_widget)

        except Exception as exc:
            logger.error("Wallets table refresh failed: %s", exc)

    def _on_add_wallet(self):
        dlg = AddWalletDialog(self)
        if dlg.exec():
            addr = dlg.address_input.text().strip()
            topic = dlg.topic_input.currentText() or None
            notes = dlg.notes_input.text().strip() or None
            if addr:
                self._svc.add_wallet(addr, basket_topic=topic, notes=notes)
                self.refresh_table()

    def _on_import_csv(self):
        file_path, _ = QFileDialog.getOpenFileName(
            self, "Import Wallets CSV", "", "CSV Files (*.csv);;All Files (*)"
        )
        if file_path:
            count = self._svc.import_from_csv(file_path)
            QMessageBox.information(self, "Import Complete", f"Imported {count} wallets.")
            self.refresh_table()

    def _toggle_wallet(self, wallet_id: int):
        self._svc.toggle_active(wallet_id)
        self.refresh_table()

    def _toggle_bot(self, wallet_id: int):
        self._svc.toggle_bot_suspect(wallet_id)
        self.refresh_table()
