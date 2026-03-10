"""Settings tab - editable application configuration with Live Status panel."""
from __future__ import annotations

import logging

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
    QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from app.config.settings import get_settings

logger = logging.getLogger(__name__)


class SettingsTab(QWidget):
    """Tab for viewing and editing application settings."""

    def __init__(self, async_runner=None, parent=None):
        super().__init__(parent)
        self._async_runner = async_runner
        self._setup_ui()
        self._load_settings()

        self._live_status_timer = QTimer(self)
        self._live_status_timer.timeout.connect(self._refresh_live_status)
        self._live_status_timer.start(5000)

    def _setup_ui(self):
        outer_layout = QVBoxLayout(self)
        outer_layout.setContentsMargins(16, 16, 16, 16)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll_widget = QWidget()
        layout = QVBoxLayout(scroll_widget)

        # --- Live Status Panel ---
        live_group = QGroupBox("Live Trading Status")
        live_group.setStyleSheet("QGroupBox { border: 2px solid #b30000; }")
        live_layout = QVBoxLayout(live_group)

        self._live_status_label = QLabel("LIVE DISABLED")
        self._live_status_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._live_status_label.setStyleSheet(
            "font-size: 16px; font-weight: bold; padding: 8px; "
            "background-color: #16213e; border-radius: 4px;"
        )
        live_layout.addWidget(self._live_status_label)

        live_info = QFormLayout()
        self._live_wallet_label = QLabel("—")
        live_info.addRow("Wallet / Funder:", self._live_wallet_label)
        self._live_cred_label = QLabel("—")
        live_info.addRow("Credential Status:", self._live_cred_label)
        self._live_conn_label = QLabel("—")
        live_info.addRow("Connection Test:", self._live_conn_label)
        self._live_orders_label = QLabel("—")
        live_info.addRow("Open Live Orders:", self._live_orders_label)
        self._live_positions_label = QLabel("—")
        live_info.addRow("Open Live Positions:", self._live_positions_label)
        live_layout.addLayout(live_info)

        live_btn_layout = QHBoxLayout()
        self._test_conn_btn = QPushButton("Test Live Connection")
        self._test_conn_btn.clicked.connect(self._on_test_connection)
        live_btn_layout.addWidget(self._test_conn_btn)

        self._cancel_all_btn = QPushButton("Cancel All Live Orders")
        self._cancel_all_btn.setStyleSheet(
            "background-color: #b30000; color: white; font-weight: bold;"
        )
        self._cancel_all_btn.clicked.connect(self._on_cancel_all_orders)
        live_btn_layout.addWidget(self._cancel_all_btn)
        live_layout.addLayout(live_btn_layout)

        layout.addWidget(live_group)

        # --- Polymarket Credentials ---
        creds_group = QGroupBox("Polymarket Credentials")
        creds_group.setStyleSheet(
            "QGroupBox { border: 1px solid #4a3000; } "
            "QGroupBox::title { color: #ffaa00; }"
        )
        creds_form = QFormLayout(creds_group)

        creds_note = QLabel(
            "Enter your credentials here instead of editing .env manually. "
            "Values are saved to .env when you click Save Settings. "
            "Private key and secret fields are masked for safety."
        )
        creds_note.setWordWrap(True)
        creds_note.setStyleSheet("color: #a0a0b0; font-size: 11px; padding-bottom: 4px;")
        creds_form.addRow(creds_note)

        self._cred_private_key = QLineEdit()
        self._cred_private_key.setEchoMode(QLineEdit.EchoMode.Password)
        self._cred_private_key.setPlaceholderText("0x... (required for live trading)")
        creds_form.addRow("Private Key:", self._cred_private_key)

        self._cred_api_key = QLineEdit()
        self._cred_api_key.setPlaceholderText("(optional — derived from private key if blank)")
        creds_form.addRow("API Key:", self._cred_api_key)

        self._cred_api_secret = QLineEdit()
        self._cred_api_secret.setEchoMode(QLineEdit.EchoMode.Password)
        self._cred_api_secret.setPlaceholderText("(optional — derived from private key if blank)")
        creds_form.addRow("API Secret:", self._cred_api_secret)

        self._cred_passphrase = QLineEdit()
        self._cred_passphrase.setEchoMode(QLineEdit.EchoMode.Password)
        self._cred_passphrase.setPlaceholderText("(optional — derived from private key if blank)")
        creds_form.addRow("Passphrase:", self._cred_passphrase)

        self._cred_funder = QLineEdit()
        self._cred_funder.setPlaceholderText("0x... (required only for proxy/Magic wallets)")
        creds_form.addRow("Funder Address:", self._cred_funder)

        self._cred_sig_type = QComboBox()
        self._cred_sig_type.addItem("0 — EOA (MetaMask / hardware wallet)", 0)
        self._cred_sig_type.addItem("1 — Magic (Polymarket email login)", 1)
        self._cred_sig_type.addItem("2 — Proxy (browser extension / Gnosis Safe)", 2)
        creds_form.addRow("Signature Type:", self._cred_sig_type)

        creds_btn_row = QHBoxLayout()
        self._cred_toggle_vis_btn = QPushButton("Show / Hide Secrets")
        self._cred_toggle_vis_btn.setFixedWidth(160)
        self._cred_toggle_vis_btn.clicked.connect(self._toggle_secret_visibility)
        creds_btn_row.addWidget(self._cred_toggle_vis_btn)

        self._cred_clear_btn = QPushButton("Clear All Credentials")
        self._cred_clear_btn.setFixedWidth(160)
        self._cred_clear_btn.setStyleSheet("color: #ff6666;")
        self._cred_clear_btn.clicked.connect(self._clear_credentials)
        creds_btn_row.addWidget(self._cred_clear_btn)
        creds_btn_row.addStretch()
        creds_form.addRow(creds_btn_row)

        layout.addWidget(creds_group)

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

        # --- Live Trading Config ---
        live_cfg_group = QGroupBox("Live Trading Configuration")
        live_cfg_form = QFormLayout(live_cfg_group)

        self._live_size_spin = QDoubleSpinBox()
        self._live_size_spin.setRange(0.01, 10000.0)
        self._live_size_spin.setSingleStep(1.0)
        self._live_size_spin.setDecimals(2)
        self._live_size_spin.setPrefix("$")
        live_cfg_form.addRow("Live Default Size:", self._live_size_spin)

        self._live_slippage_spin = QSpinBox()
        self._live_slippage_spin.setRange(0, 1000)
        self._live_slippage_spin.setSuffix(" bps")
        live_cfg_form.addRow("Max Slippage:", self._live_slippage_spin)

        self._live_max_orders_spin = QSpinBox()
        self._live_max_orders_spin.setRange(1, 100)
        live_cfg_form.addRow("Max Open Orders:", self._live_max_orders_spin)

        self._live_stale_spin = QSpinBox()
        self._live_stale_spin.setRange(10, 86400)
        self._live_stale_spin.setSuffix(" seconds")
        live_cfg_form.addRow("Stale Order Timeout:", self._live_stale_spin)

        self._live_cancel_shutdown_check = QCheckBox("Cancel open orders on shutdown")
        live_cfg_form.addRow(self._live_cancel_shutdown_check)

        self._live_order_type_combo = QComboBox()
        self._live_order_type_combo.addItems(["GTC", "FOK", "FAK"])
        live_cfg_form.addRow("Order Type:", self._live_order_type_combo)

        layout.addWidget(live_cfg_group)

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

        self._cred_private_key.setText(settings.poly_private_key or "")
        self._cred_api_key.setText(settings.poly_api_key or "")
        self._cred_api_secret.setText(settings.poly_api_secret or "")
        self._cred_passphrase.setText(settings.poly_passphrase or "")
        self._cred_funder.setText(settings.poly_funder_address or "")
        sig_idx = self._cred_sig_type.findData(settings.poly_signature_type)
        if sig_idx >= 0:
            self._cred_sig_type.setCurrentIndex(sig_idx)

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

        self._live_size_spin.setValue(settings.live_default_size)
        self._live_slippage_spin.setValue(settings.live_max_slippage_bps)
        self._live_max_orders_spin.setValue(settings.live_max_open_orders)
        self._live_stale_spin.setValue(settings.live_stale_order_seconds)
        self._live_cancel_shutdown_check.setChecked(settings.live_cancel_on_shutdown)
        idx = self._live_order_type_combo.findText(settings.live_order_type)
        if idx >= 0:
            self._live_order_type_combo.setCurrentIndex(idx)

        self._market_refresh_spin.setValue(settings.market_refresh_seconds)
        self._wallet_refresh_spin.setValue(settings.wallet_refresh_seconds)
        self._metric_recalc_spin.setValue(settings.metric_recalc_seconds)

        self._ws_enabled_check.setChecked(settings.ws_enabled)
        self._live_enabled_check.setChecked(settings.app_mode == "live")

        self._update_kill_switch_display(settings.kill_switch_active)
        self._refresh_live_status()

    def _save_settings(self):
        try:
            settings = get_settings()

            old_key = settings.poly_private_key
            old_api = settings.poly_api_key

            settings.poly_private_key = self._cred_private_key.text().strip() or None
            settings.poly_api_key = self._cred_api_key.text().strip() or None
            settings.poly_api_secret = self._cred_api_secret.text().strip() or None
            settings.poly_passphrase = self._cred_passphrase.text().strip() or None
            settings.poly_funder_address = self._cred_funder.text().strip() or None
            settings.poly_signature_type = self._cred_sig_type.currentData()

            creds_changed = (
                settings.poly_private_key != old_key
                or settings.poly_api_key != old_api
            )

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

            settings.live_default_size = self._live_size_spin.value()
            settings.live_max_slippage_bps = self._live_slippage_spin.value()
            settings.live_max_open_orders = self._live_max_orders_spin.value()
            settings.live_stale_order_seconds = self._live_stale_spin.value()
            settings.live_cancel_on_shutdown = self._live_cancel_shutdown_check.isChecked()
            settings.live_order_type = self._live_order_type_combo.currentText()

            settings.market_refresh_seconds = self._market_refresh_spin.value()
            settings.wallet_refresh_seconds = self._wallet_refresh_spin.value()
            settings.metric_recalc_seconds = self._metric_recalc_spin.value()

            settings.ws_enabled = self._ws_enabled_check.isChecked()

            if self._live_enabled_check.isChecked():
                if not settings.live_credentials_present:
                    QMessageBox.warning(
                        self, "Cannot Enable Live Mode",
                        "Live trading requires at minimum a Private Key.\n"
                        "Enter it in the Polymarket Credentials section above."
                    )
                    self._live_enabled_check.setChecked(False)
                else:
                    settings.app_mode = "live"
            else:
                settings.app_mode = "paper"

            settings.save_to_env()

            if creds_changed:
                from app.providers.clob_client import reset_authenticated_clob_client
                reset_authenticated_clob_client()

            self._refresh_live_status()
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

    # ---- Credential Helpers ----

    def _toggle_secret_visibility(self):
        """Toggle between masked and plain-text display for secret fields."""
        fields = [self._cred_private_key, self._cred_api_secret, self._cred_passphrase]
        currently_hidden = fields[0].echoMode() == QLineEdit.EchoMode.Password
        new_mode = QLineEdit.EchoMode.Normal if currently_hidden else QLineEdit.EchoMode.Password
        for f in fields:
            f.setEchoMode(new_mode)

    def _clear_credentials(self):
        """Wipe all credential fields (does NOT save until Save Settings is clicked)."""
        reply = QMessageBox.question(
            self,
            "Clear Credentials",
            "Clear all credential fields?\n\n"
            "This does NOT take effect until you click Save Settings.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._cred_private_key.clear()
            self._cred_api_key.clear()
            self._cred_api_secret.clear()
            self._cred_passphrase.clear()
            self._cred_funder.clear()
            self._cred_sig_type.setCurrentIndex(0)

    # ---- Live Status Panel ----

    def _refresh_live_status(self):
        """Update the live trading status indicators based on saved settings and UI state."""
        try:
            settings = get_settings()

            has_pk = bool(self._cred_private_key.text().strip()) if hasattr(self, "_cred_private_key") else bool(settings.poly_private_key)
            has_api = all([
                self._cred_api_key.text().strip() if hasattr(self, "_cred_api_key") else settings.poly_api_key,
                self._cred_api_secret.text().strip() if hasattr(self, "_cred_api_secret") else settings.poly_api_secret,
                self._cred_passphrase.text().strip() if hasattr(self, "_cred_passphrase") else settings.poly_passphrase,
            ])
            funder = (self._cred_funder.text().strip() if hasattr(self, "_cred_funder") else settings.poly_funder_address) or ""

            if settings.app_mode != "live":
                label_text = "LIVE DISABLED"
                if has_pk:
                    label_text += "  (credentials entered — enable live toggle to arm)"
                self._live_status_label.setText(label_text)
                self._live_status_label.setStyleSheet(
                    "font-size: 16px; font-weight: bold; padding: 8px; "
                    "background-color: #16213e; color: #a0a0b0; border-radius: 4px;"
                )
            else:
                self._live_status_label.setText("LIVE ARMED" if has_pk else "LIVE MODE (no key)")
                self._live_status_label.setStyleSheet(
                    "font-size: 16px; font-weight: bold; padding: 8px; "
                    "background-color: #b30000; color: #ffffff; border-radius: 4px;"
                )

            if funder:
                self._live_wallet_label.setText(f"{funder[:10]}...{funder[-6:]}" if len(funder) > 20 else funder)
            elif has_pk:
                self._live_wallet_label.setText("(derived from private key)")
            else:
                self._live_wallet_label.setText("NOT SET")

            if has_api:
                self._live_cred_label.setText("Explicit API key/secret/passphrase")
                self._live_cred_label.setStyleSheet("color: #44ff44;")
            elif has_pk:
                self._live_cred_label.setText("Will derive from private key")
                self._live_cred_label.setStyleSheet("color: #ffaa00;")
            else:
                self._live_cred_label.setText("MISSING")
                self._live_cred_label.setStyleSheet("color: #ff4444;")

            from app.providers.clob_client import get_authenticated_clob_client
            auth = get_authenticated_clob_client()
            if auth.is_ready:
                self._live_conn_label.setText("Connected")
                self._live_conn_label.setStyleSheet("color: #44ff44;")
            else:
                self._live_conn_label.setText("Not connected")
                self._live_conn_label.setStyleSheet("color: #ff4444;")

            from app.services.live_helpers import get_live_open_order_count, get_live_open_position_count
            self._live_orders_label.setText(str(get_live_open_order_count()))
            self._live_positions_label.setText(str(get_live_open_position_count()))

        except Exception as exc:
            logger.debug("Live status refresh error: %s", exc)

    def _on_test_connection(self):
        """Run a live connectivity test using the current (possibly unsaved) credentials."""
        pk = self._cred_private_key.text().strip()
        if not pk:
            QMessageBox.warning(
                self, "No Private Key",
                "Enter your Private Key in the Polymarket Credentials section first."
            )
            return

        settings = get_settings()
        settings.poly_private_key = pk
        settings.poly_api_key = self._cred_api_key.text().strip() or None
        settings.poly_api_secret = self._cred_api_secret.text().strip() or None
        settings.poly_passphrase = self._cred_passphrase.text().strip() or None
        settings.poly_funder_address = self._cred_funder.text().strip() or None
        settings.poly_signature_type = self._cred_sig_type.currentData()

        from app.providers.clob_client import reset_authenticated_clob_client
        reset_authenticated_clob_client()

        from app.providers.clob_client import get_authenticated_clob_client
        auth = get_authenticated_clob_client()

        if not auth.is_ready:
            ok = auth.initialize()
            if not ok:
                QMessageBox.critical(
                    self, "Init Failed",
                    f"Failed to initialize authenticated client:\n{auth.init_error}"
                )
                return

        success, msg = auth.test_connectivity()
        if success:
            addr = auth.get_account_address() or "unknown"
            QMessageBox.information(
                self, "Connection OK",
                f"Authenticated connection successful.\nWallet: {addr}"
            )
        else:
            QMessageBox.critical(self, "Connection Failed", f"Test failed:\n{msg}")

        self._refresh_live_status()

    def _on_cancel_all_orders(self):
        """Cancel all open live orders (with confirmation)."""
        reply = QMessageBox.warning(
            self,
            "Cancel All Live Orders",
            "Are you sure you want to cancel ALL open live orders?\n\n"
            "This action cannot be undone.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        from app.providers.clob_client import get_authenticated_clob_client
        auth = get_authenticated_clob_client()

        if not auth.is_ready:
            QMessageBox.warning(self, "Not Connected", "Authenticated client is not initialized.")
            return

        try:
            resp = auth.cancel_all_orders()
            QMessageBox.information(
                self, "Orders Cancelled",
                f"Cancel all request sent.\nResponse: {str(resp)[:200]}"
            )
        except Exception as exc:
            QMessageBox.critical(self, "Error", f"Failed to cancel orders:\n{exc}")

        self._refresh_live_status()
