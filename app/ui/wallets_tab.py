"""Wallets tab - manage wallet baskets with auto-discovery support."""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QHeaderView,
    QLabel, QLineEdit, QPushButton, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget, QMessageBox,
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
    """Tab for managing wallet baskets with auto-discovery info."""

    def __init__(self, async_runner=None, parent=None):
        super().__init__(parent)
        self._svc = WalletRegistryService()
        self._scoring = WalletScoringService()
        self._async_runner = async_runner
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

        discover_btn = QPushButton("Discover Wallets Now")
        discover_btn.setStyleSheet("color: #44ccff;")
        discover_btn.clicked.connect(self._on_discover)
        toolbar.addWidget(discover_btn)

        rebuild_btn = QPushButton("Rebuild Baskets Now")
        rebuild_btn.setStyleSheet("color: #ffaa00;")
        rebuild_btn.clicked.connect(self._on_rebuild)
        toolbar.addWidget(rebuild_btn)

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
        self._table.setColumnCount(11)
        self._table.setHorizontalHeaderLabels([
            "Address", "Source", "Membership", "Topic", "Score",
            "Win Rate 7d", "Edge 7d", "Bot?", "Cluster", "Reason", "Actions",
        ])
        self._table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self._table.setAlternatingRowColors(True)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self._table)

    def refresh_table(self):
        try:
            topic = self._topic_filter.currentData()
            wallets = self._svc.get_all_wallets()

            rows = []
            for w in wallets:
                memberships = self._svc.get_memberships_for_wallet(w.id)
                if topic:
                    memberships = [m for m in memberships if m.topic == topic]
                    if not memberships and w.basket_topic != topic:
                        continue

                metric = self._scoring.get_latest_metric(w.id)

                best_mbr = None
                if memberships:
                    for m in memberships:
                        if m.status in ("accepted", "manual"):
                            best_mbr = m
                            break
                    if not best_mbr:
                        best_mbr = memberships[0]

                rows.append((w, metric, best_mbr, memberships))

            self._count_label.setText(f"{len(rows)} wallets")
            self._table.setRowCount(len(rows))

            for i, (w, metric, mbr, all_mbrs) in enumerate(rows):
                self._table.setItem(i, 0, QTableWidgetItem(truncate_address(w.wallet_address)))

                source = "Auto" if w.auto_discovered else "Manual"
                source_item = QTableWidgetItem(source)
                if w.auto_discovered:
                    source_item.setForeground(Qt.GlobalColor.cyan)
                self._table.setItem(i, 1, source_item)

                status = mbr.status if mbr else "none"
                status_item = QTableWidgetItem(status.capitalize())
                color_map = {
                    "accepted": Qt.GlobalColor.green,
                    "manual": Qt.GlobalColor.blue,
                    "candidate": Qt.GlobalColor.yellow,
                    "rejected": Qt.GlobalColor.red,
                }
                if status in color_map:
                    status_item.setForeground(color_map[status])
                self._table.setItem(i, 2, status_item)

                topics = ", ".join(m.topic for m in all_mbrs) if all_mbrs else (w.basket_topic or "—")
                self._table.setItem(i, 3, QTableWidgetItem(topics))

                score = fmt_pct(mbr.membership_score) if mbr and mbr.membership_score is not None else "—"
                self._table.setItem(i, 4, QTableWidgetItem(score))

                wr = fmt_pct(metric.win_proxy_7d) if metric and metric.win_proxy_7d is not None else "—"
                self._table.setItem(i, 5, QTableWidgetItem(wr))

                edge = fmt_pct(metric.avg_entry_quality_7d) if metric and metric.avg_entry_quality_7d is not None else "—"
                self._table.setItem(i, 6, QTableWidgetItem(edge))

                bot_item = QTableWidgetItem("Yes" if w.is_bot_suspect else "No")
                if w.is_bot_suspect:
                    bot_item.setForeground(Qt.GlobalColor.red)
                self._table.setItem(i, 7, bot_item)

                self._table.setItem(i, 8, QTableWidgetItem(w.cluster_id or "—"))

                reason = mbr.rejection_reason if mbr and mbr.rejection_reason else "—"
                reason_item = QTableWidgetItem(reason[:40])
                reason_item.setToolTip(reason)
                self._table.setItem(i, 9, reason_item)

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

                self._table.setCellWidget(i, 10, actions_widget)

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

    def _on_discover(self):
        if self._async_runner:
            async def _run():
                from app.services.topic_basket_builder_service import TopicBasketBuilderService
                builder = TopicBasketBuilderService()
                await builder.build_all_topics()
            self._async_runner(_run(), self.refresh_table)

    def _on_rebuild(self):
        if self._async_runner:
            async def _run():
                from app.services.topic_basket_builder_service import TopicBasketBuilderService
                builder = TopicBasketBuilderService()
                await builder.build_all_topics()
            self._async_runner(_run(), self.refresh_table)

    def _toggle_wallet(self, wallet_id: int):
        self._svc.toggle_active(wallet_id)
        self.refresh_table()

    def _toggle_bot(self, wallet_id: int):
        self._svc.toggle_bot_suspect(wallet_id)
        self.refresh_table()
