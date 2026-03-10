"""Settings tab - editable application configuration."""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
    QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from app.config.settings import get_settings

logger = logging.getLogger(__name__)


class SettingsTab(QWidget):
    """Tab for viewing and editing application settings."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._setup_ui()
        self._load_settings()

    def _setup_ui(self):
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(16, 16, 16, 16)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll_widget = QWidget()
        layout = QVBoxLayout(scroll_widget)

        # --- Topics ---
        topics_group = QGroupBox("Topic Filters")
        topics_form = QFormLayout(topics_group)
        self._topics_input = QLineEdit()
        self._topics_input.setPlaceholderText("politics,crypto,macro")
        topics_form.addRow("Watched Topics (comma-separated):", self._topics_input)
        layout.addWidget(topics_group)

        # --- Signal Engine ---
        signal_group = QGroupBox("Signal Engine")
        signal_form = QFormLayout(signal_group)

        self._consensus_spin = QDoubleSpinBox()
        self._consensus_spin.setRange(0.5, 1.0)
        self._consensus_spin.setSingleStep(0.05)
        self._consensus_spin.setDecimals(2)
        signal_form.addRow("Consensus Threshold:", self._consensus_spin)

        self._min_wallets_spin = QSpinBox()
        self._min_wallets_spin.setRange(1, 50)
        signal_form.addRow("Min Independent Wallets:", self._min_wallets_spin)

        self._max_cooked_spin = QDoubleSpinBox()
        self._max_cooked_spin.setRange(0.0, 1.0)
        self._max_cooked_spin.setSingleStep(0.01)
        self._max_cooked_spin.setDecimals(3)
        signal_form.addRow("Max Cooked Delta:", self._max_cooked_spin)

        self._max_spread_spin = QDoubleSpinBox()
        self._max_spread_spin.setRange(0.0, 1.0)
        self._max_spread_spin.setSingleStep(0.01)
        self._max_spread_spin.setDecimals(3)
        signal_form.addRow("Max Spread:", self._max_spread_spin)

        self._cooldown_spin = QSpinBox()
        self._cooldown_spin.setRange(0, 86400)
        self._cooldown_spin.setSuffix(" seconds")
        signal_form.addRow("Signal Cooldown:", self._cooldown_spin)

        self._price_band_spin = QDoubleSpinBox()
        self._price_band_spin.setRange(0.0, 1.0)
        self._price_band_spin.setSingleStep(0.01)
        self._price_band_spin.setDecimals(3)
        signal_form.addRow("Max Price Band Width:", self._price_band_spin)

        self._time_band_spin = QSpinBox()
        self._time_band_spin.setRange(60, 86400)
        self._time_band_spin.setSuffix(" seconds")
        signal_form.addRow("Max Time Band:", self._time_band_spin)

        layout.addWidget(signal_group)

        # --- Paper Trading ---
        paper_group = QGroupBox("Paper Trading")
        paper_form = QFormLayout(paper_group)

        self._paper_size_spin = QDoubleSpinBox()
        self._paper_size_spin.setRange(0.01, 10000.0)
        self._paper_size_spin.setSingleStep(1.0)
        self._paper_size_spin.setDecimals(2)
        self._paper_size_spin.setPrefix("$")
        paper_form.addRow("Default Position Size:", self._paper_size_spin)

        self._max_positions_spin = QSpinBox()
        self._max_positions_spin.setRange(1, 100)
        paper_form.addRow("Max Open Positions:", self._max_positions_spin)

        self._max_daily_loss_spin = QDoubleSpinBox()
        self._max_daily_loss_spin.setRange(0.0, 100000.0)
        self._max_daily_loss_spin.setSingleStep(10.0)
        self._max_daily_loss_spin.setPrefix("$")
        paper_form.addRow("Max Daily Loss:", self._max_daily_loss_spin)

        self._target_profit_spin = QDoubleSpinBox()
        self._target_profit_spin.setRange(0.0, 1.0)
        self._target_profit_spin.setSingleStep(0.01)
        self._target_profit_spin.setDecimals(3)
        paper_form.addRow("Target Profit %:", self._target_profit_spin)

        self._stop_loss_spin = QDoubleSpinBox()
        self._stop_loss_spin.setRange(0.0, 1.0)
        self._stop_loss_spin.setSingleStep(0.01)
        self._stop_loss_spin.setDecimals(3)
        paper_form.addRow("Stop Loss %:", self._stop_loss_spin)

        layout.addWidget(paper_group)

        # --- Polling ---
        polling_group = QGroupBox("Polling Intervals")
        polling_form = QFormLayout(polling_group)

        self._market_refresh_spin = QSpinBox()
        self._market_refresh_spin.setRange(10, 3600)
        self._market_refresh_spin.setSuffix(" seconds")
        polling_form.addRow("Market Refresh:", self._market_refresh_spin)

        self._wallet_refresh_spin = QSpinBox()
        self._wallet_refresh_spin.setRange(30, 3600)
        self._wallet_refresh_spin.setSuffix(" seconds")
        polling_form.addRow("Wallet Refresh:", self._wallet_refresh_spin)

        self._metric_recalc_spin = QSpinBox()
        self._metric_recalc_spin.setRange(60, 7200)
        self._metric_recalc_spin.setSuffix(" seconds")
        polling_form.addRow("Metric Recalc:", self._metric_recalc_spin)

        layout.addWidget(polling_group)

        # --- Toggles ---
        toggles_group = QGroupBox("Feature Toggles")
        toggles_form = QFormLayout(toggles_group)

        self._ws_enabled_check = QCheckBox("Enable WebSocket streaming")
        toggles_form.addRow(self._ws_enabled_check)

        self._live_enabled_check = QCheckBox("Enable Live Trading (requires credentials)")
        self._live_enabled_check.setStyleSheet("color: #ff4444;")
        toggles_form.addRow(self._live_enabled_check)

        layout.addWidget(toggles_group)

        # --- Kill Switch ---
        kill_group = QGroupBox("Emergency Controls")
        kill_layout = QVBoxLayout(kill_group)

        self._kill_switch_btn = QPushButton("KILL SWITCH - Stop All Trading")
        self._kill_switch_btn.setObjectName("killSwitch")
        self._kill_switch_btn.clicked.connect(self._toggle_kill_switch)
        kill_layout.addWidget(self._kill_switch_btn)

        self._kill_status_label = QLabel("Kill switch: INACTIVE")
        self._kill_status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        kill_layout.addWidget(self._kill_status_label)

        layout.addWidget(kill_group)

        layout.addStretch()

        scroll.setWidget(scroll_widget)
        outer_layout.addWidget(scroll)

        # Save button
        btn_layout = QHBoxLayout()
        btn_layout.addStretch()

        save_btn = QPushButton("Save Settings")
        save_btn.setStyleSheet("font-weight: bold; padding: 8px 24px;")
        save_btn.clicked.connect(self._save_settings)
        btn_layout.addWidget(save_btn)

        reload_btn = QPushButton("Reload from Disk")
        reload_btn.clicked.connect(self._load_settings)
        btn_layout.addWidget(reload_btn)

        outer_layout.addLayout(btn_layout)

    def _load_settings(self):
        settings = get_settings(reload=True)

        self._topics_input.setText(settings.watched_topics)
        self._consensus_spin.setValue(settings.consensus_threshold)
        self._min_wallets_spin.setValue(settings.min_independent_wallets)
        self._max_cooked_spin.setValue(settings.max_cooked_delta)
        self._max_spread_spin.setValue(settings.max_spread)
        self._cooldown_spin.setValue(settings.signal_cooldown_seconds)
        self._price_band_spin.setValue(settings.max_price_band_width)
        self._time_band_spin.setValue(settings.max_time_band_seconds)

        self._paper_size_spin.setValue(settings.paper_default_size)
        self._max_positions_spin.setValue(settings.max_open_positions)
        self._max_daily_loss_spin.setValue(settings.max_daily_loss)
        self._target_profit_spin.setValue(settings.paper_target_profit_pct)
        self._stop_loss_spin.setValue(settings.paper_stop_loss_pct)

        self._market_refresh_spin.setValue(settings.market_refresh_seconds)
        self._wallet_refresh_spin.setValue(settings.wallet_refresh_seconds)
        self._metric_recalc_spin.setValue(settings.metric_recalc_seconds)

        self._ws_enabled_check.setChecked(settings.ws_enabled)
        self._live_enabled_check.setChecked(settings.app_mode == "live")

        self._update_kill_switch_display(settings.kill_switch_active)

    def _save_settings(self):
        try:
            settings = get_settings()

            settings.watched_topics = self._topics_input.text()
            settings.consensus_threshold = self._consensus_spin.value()
            settings.min_independent_wallets = self._min_wallets_spin.value()
            settings.max_cooked_delta = self._max_cooked_spin.value()
            settings.max_spread = self._max_spread_spin.value()
            settings.signal_cooldown_seconds = self._cooldown_spin.value()
            settings.max_price_band_width = self._price_band_spin.value()
            settings.max_time_band_seconds = self._time_band_spin.value()

            settings.paper_default_size = self._paper_size_spin.value()
            settings.max_open_positions = self._max_positions_spin.value()
            settings.max_daily_loss = self._max_daily_loss_spin.value()
            settings.paper_target_profit_pct = self._target_profit_spin.value()
            settings.paper_stop_loss_pct = self._stop_loss_spin.value()

            settings.market_refresh_seconds = self._market_refresh_spin.value()
            settings.wallet_refresh_seconds = self._wallet_refresh_spin.value()
            settings.metric_recalc_seconds = self._metric_recalc_spin.value()

            settings.ws_enabled = self._ws_enabled_check.isChecked()

            if self._live_enabled_check.isChecked():
                if not settings.live_credentials_present:
                    QMessageBox.warning(
                        self, "Cannot Enable Live Mode",
                        "Live trading requires POLY_PRIVATE_KEY, POLY_API_KEY, "
                        "POLY_API_SECRET, and POLY_PASSPHRASE in .env"
                    )
                    self._live_enabled_check.setChecked(False)
                else:
                    settings.app_mode = "live"
            else:
                settings.app_mode = "paper"

            settings.save_to_env()
            QMessageBox.information(self, "Settings Saved", "Settings have been saved to .env")

        except Exception as exc:
            logger.error("Failed to save settings: %s", exc)
            QMessageBox.critical(self, "Error", f"Failed to save settings: {exc}")

    def _toggle_kill_switch(self):
        settings = get_settings()
        settings.kill_switch_active = not settings.kill_switch_active
        self._update_kill_switch_display(settings.kill_switch_active)

        status = "ACTIVATED" if settings.kill_switch_active else "DEACTIVATED"
        logger.warning("Kill switch %s", status)

    def _update_kill_switch_display(self, active: bool):
        if active:
            self._kill_switch_btn.setText("KILL SWITCH ACTIVE - Click to Resume")
            self._kill_switch_btn.setStyleSheet("background-color: #ff0000; color: white; font-weight: bold; font-size: 14px; padding: 10px;")
            self._kill_status_label.setText("Kill switch: ACTIVE - All new trades halted")
            self._kill_status_label.setStyleSheet("color: #ff4444; font-weight: bold;")
        else:
            self._kill_switch_btn.setText("KILL SWITCH - Stop All Trading")
            self._kill_switch_btn.setObjectName("killSwitch")
            self._kill_status_label.setText("Kill switch: INACTIVE")
            self._kill_status_label.setStyleSheet("color: #44ff44;")
