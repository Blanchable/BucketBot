"""Dashboard tab showing summary stats and recent events."""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QFrame, QGridLayout, QGroupBox, QHBoxLayout, QLabel, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from app.config.settings import get_settings
from app.services.market_discovery_service import MarketDiscoveryService
from app.services.paper_execution_service import PaperExecutionService
from app.services.risk_service import RiskService
from app.services.signal_engine_service import SignalEngineService
from app.services.wallet_registry_service import WalletRegistryService
from app.utils.formatting import fmt_usd, fmt_int, fmt_pct
from app.utils.time_utils import fmt_ts


class StatCard(QFrame):
    """A simple stat card widget."""

    def __init__(self, title: str, value: str = "—", parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setStyleSheet("""
            QFrame { background-color: #16213e; border: 1px solid #2a2a4e; border-radius: 6px; padding: 8px; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)

        self._title_label = QLabel(title)
        self._title_label.setStyleSheet("color: #a0a0b0; font-size: 11px;")
        layout.addWidget(self._title_label)

        self._value_label = QLabel(value)
        self._value_label.setStyleSheet("color: #e0e0e0; font-size: 22px; font-weight: bold;")
        layout.addWidget(self._value_label)

    def set_value(self, value: str) -> None:
        self._value_label.setText(value)


class DashboardTab(QWidget):
    """Main dashboard overview tab."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._setup_ui()

        self._refresh_timer = QTimer(self)
        self._refresh_timer.timeout.connect(self.refresh)
        self._refresh_timer.start(5000)

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setSpacing(12)
        layout.setContentsMargins(16, 16, 16, 16)

        header = QLabel("Wallet Basket Signal Bot")
        header.setObjectName("headerLabel")
        layout.addWidget(header)

        settings = get_settings()
        mode_text = f"Mode: {settings.app_mode.upper()}"
        self._mode_label = QLabel(mode_text)
        self._mode_label.setObjectName("statusLabel")
        if settings.app_mode == "live":
            self._mode_label.setStyleSheet("color: #ff4444; font-weight: bold;")
        else:
            self._mode_label.setStyleSheet("color: #44ff44; font-weight: bold;")
        layout.addWidget(self._mode_label)

        if settings.app_mode == "live":
            warning = QLabel("WARNING: LIVE TRADING MODE ACTIVE")
            warning.setObjectName("warningBanner")
            warning.setAlignment(Qt.AlignmentFlag.AlignCenter)
            layout.addWidget(warning)

        cards_layout = QGridLayout()
        cards_layout.setSpacing(12)

        self._card_markets = StatCard("Active Markets")
        self._card_wallets = StatCard("Tracked Wallets")
        self._card_signals = StatCard("Signals Today")
        self._card_open_pos = StatCard("Open Positions")
        self._card_pnl = StatCard("Paper PnL Today")
        self._card_status = StatCard("Status", "Running")
        self._card_live_orders = StatCard("Live Orders")
        self._card_live_pnl = StatCard("Live PnL Today")

        cards_layout.addWidget(self._card_markets, 0, 0)
        cards_layout.addWidget(self._card_wallets, 0, 1)
        cards_layout.addWidget(self._card_signals, 0, 2)
        cards_layout.addWidget(self._card_open_pos, 1, 0)
        cards_layout.addWidget(self._card_pnl, 1, 1)
        cards_layout.addWidget(self._card_status, 1, 2)
        cards_layout.addWidget(self._card_live_orders, 2, 0)
        cards_layout.addWidget(self._card_live_pnl, 2, 1)

        layout.addLayout(cards_layout)

        signals_group = QGroupBox("Recent Signals")
        signals_layout = QVBoxLayout(signals_group)
        self._signals_table = QTableWidget()
        self._signals_table.setColumnCount(5)
        self._signals_table.setHorizontalHeaderLabels(["Time", "Market", "Direction", "Confidence", "Status"])
        self._signals_table.horizontalHeader().setStretchLastSection(True)
        self._signals_table.setAlternatingRowColors(True)
        self._signals_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        signals_layout.addWidget(self._signals_table)
        layout.addWidget(signals_group)

        layout.addStretch()

    def refresh(self):
        try:
            markets = MarketDiscoveryService.get_active_markets()
            self._card_markets.set_value(fmt_int(len(markets)))

            wallet_count = WalletRegistryService.wallet_count()
            self._card_wallets.set_value(fmt_int(wallet_count))

            signal_count = SignalEngineService.get_today_signal_count()
            self._card_signals.set_value(fmt_int(signal_count))

            open_pos = RiskService.get_open_position_count()
            self._card_open_pos.set_value(fmt_int(open_pos))

            daily_pnl = RiskService.get_daily_pnl()
            self._card_pnl.set_value(fmt_usd(daily_pnl))

            settings = get_settings()
            if settings.kill_switch_active:
                status = "KILLED"
            elif settings.is_live:
                status = "LIVE"
            else:
                status = "Running"
            self._card_status.set_value(status)

            from app.services.live_helpers import get_live_open_order_count, get_live_daily_pnl
            self._card_live_orders.set_value(fmt_int(get_live_open_order_count()))
            self._card_live_pnl.set_value(fmt_usd(get_live_daily_pnl()))

            signals = SignalEngineService.get_recent_signals(limit=10)
            self._signals_table.setRowCount(len(signals))
            for i, sig in enumerate(signals):
                self._signals_table.setItem(i, 0, QTableWidgetItem(fmt_ts(sig.created_at)))
                self._signals_table.setItem(i, 1, QTableWidgetItem(str(sig.market_id)))
                self._signals_table.setItem(i, 2, QTableWidgetItem(sig.direction or ""))
                self._signals_table.setItem(i, 3, QTableWidgetItem(fmt_pct(sig.confidence)))
                self._signals_table.setItem(i, 4, QTableWidgetItem(sig.signal_status or ""))

        except Exception:
            pass
