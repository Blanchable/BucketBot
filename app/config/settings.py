"""Application settings with pydantic validation and .env loading."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Optional

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings

PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent


class AppSettings(BaseSettings):
    """Central configuration for Wallet Basket Signal Bot."""

    model_config = {"env_file": str(PROJECT_ROOT / ".env"), "env_file_encoding": "utf-8", "extra": "ignore"}

    # Core
    app_mode: str = Field(default="paper", description="paper or live")
    database_path: str = Field(default="data/wallet_basket.db")
    log_level: str = Field(default="INFO")

    # Topics
    watched_topics: str = Field(default="politics,crypto,macro")

    # Signal engine
    consensus_threshold: float = Field(default=0.80, ge=0.5, le=1.0)
    min_independent_wallets: int = Field(default=4, ge=1)
    max_price_band_width: float = Field(default=0.08, ge=0.0)
    max_time_band_seconds: int = Field(default=3600, ge=60)
    max_cooked_delta: float = Field(default=0.12, ge=0.0)
    max_spread: float = Field(default=0.10, ge=0.0)
    signal_cooldown_seconds: int = Field(default=1800, ge=0)

    # Paper trading
    paper_default_size: float = Field(default=10.0, ge=0.01)
    max_open_positions: int = Field(default=10, ge=1)
    max_daily_loss: float = Field(default=100.0, ge=0.0)

    # Polling intervals
    market_refresh_seconds: int = Field(default=120, ge=10)
    wallet_refresh_seconds: int = Field(default=300, ge=30)
    metric_recalc_seconds: int = Field(default=600, ge=60)

    # WebSocket
    ws_enabled: bool = Field(default=True)

    # Live trading credentials (optional)
    poly_private_key: Optional[str] = Field(default=None)
    poly_api_key: Optional[str] = Field(default=None)
    poly_api_secret: Optional[str] = Field(default=None)
    poly_passphrase: Optional[str] = Field(default=None)
    poly_signature_type: int = Field(default=0, ge=0, le=2, description="0=EOA, 1=Magic, 2=Proxy")
    poly_funder_address: Optional[str] = Field(default=None)

    # Live execution
    live_order_type: str = Field(default="GTC", description="GTC, FOK, or FAK")
    live_default_size: float = Field(default=5.0, ge=0.01)
    live_max_slippage_bps: int = Field(default=100, ge=0)
    live_stale_order_seconds: int = Field(default=300, ge=10)
    live_max_open_orders: int = Field(default=10, ge=1)
    live_cancel_on_shutdown: bool = Field(default=True)
    live_require_confirmation: bool = Field(default=False)

    # Auto-discovery and basket building
    discovery_enabled: bool = Field(default=True)
    discovery_refresh_seconds: int = Field(default=900, ge=60)
    candidate_markets_per_topic: int = Field(default=10, ge=1)
    candidate_wallets_per_market: int = Field(default=30, ge=1)
    basket_max_wallets_per_topic: int = Field(default=50, ge=5)
    basket_min_accepted_wallets: int = Field(default=4, ge=1)
    require_resolved_history_for_acceptance: bool = Field(default=False)
    allow_manual_wallets_without_age_gate: bool = Field(default=True)
    cluster_one_wallet_per_topic: bool = Field(default=True)

    # Wallet scoring weights
    # Column names win_proxy_* / entry_quality_* are legacy; actual computation
    # now uses resolved_win_rate and avg_entry_edge respectively (see wallet_scoring_service.py).
    win_proxy_7d_weight: float = Field(default=0.25)
    win_proxy_30d_weight: float = Field(default=0.15)
    entry_quality_7d_weight: float = Field(default=0.25)
    entry_quality_30d_weight: float = Field(default=0.10)
    specialization_bonus: float = Field(default=0.10)
    bot_suspicion_penalty: float = Field(default=0.30)
    cluster_duplication_penalty: float = Field(default=0.20)

    # Wallet inclusion
    min_wallet_age_days: int = Field(default=180, ge=0)
    min_wallet_trade_count: int = Field(default=10, ge=1)
    wallet_active_window_days: int = Field(default=30, ge=1)

    # Risk
    max_signals_per_market_per_hour: int = Field(default=2, ge=1)
    cooldown_after_stop_loss_seconds: int = Field(default=3600, ge=0)

    # Paper execution
    paper_fill_mode: str = Field(default="best_ask", description="best_ask, mid_penalty, or delayed")
    paper_slippage_bps: int = Field(default=50, ge=0)
    paper_target_profit_pct: float = Field(default=0.10, ge=0.0)
    paper_stop_loss_pct: float = Field(default=0.15, ge=0.0)
    paper_max_hold_seconds: int = Field(default=86400, ge=60)

    # Bot detection
    bot_trade_count_1h_threshold: int = Field(default=50)
    bot_min_hold_seconds: int = Field(default=30)
    bot_churn_ratio_threshold: float = Field(default=0.8)

    # Kill switch
    kill_switch_active: bool = Field(default=False)

    @field_validator("app_mode")
    @classmethod
    def validate_app_mode(cls, v: str) -> str:
        v = v.lower().strip()
        if v not in ("paper", "live"):
            raise ValueError("app_mode must be 'paper' or 'live'")
        return v

    @property
    def db_path(self) -> Path:
        p = Path(self.database_path)
        if not p.is_absolute():
            p = PROJECT_ROOT / p
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def log_dir(self) -> Path:
        d = PROJECT_ROOT / "logs"
        d.mkdir(parents=True, exist_ok=True)
        return d

    @property
    def export_dir(self) -> Path:
        d = PROJECT_ROOT / "exports"
        d.mkdir(parents=True, exist_ok=True)
        return d

    @property
    def topic_list(self) -> list[str]:
        return [t.strip().lower() for t in self.watched_topics.split(",") if t.strip()]

    @property
    def live_credentials_present(self) -> bool:
        """True if at minimum a private key is available (API creds can be derived)."""
        return bool(self.poly_private_key)

    @property
    def live_api_creds_present(self) -> bool:
        """True if explicit API key/secret/passphrase are all set."""
        return all([self.poly_api_key, self.poly_api_secret, self.poly_passphrase])

    @property
    def needs_proxy_config(self) -> bool:
        return self.poly_signature_type in (1, 2)

    @property
    def is_live(self) -> bool:
        return self.app_mode == "live" and self.live_credentials_present

    def to_dict(self) -> dict:
        return self.model_dump()

    def save_to_env(self) -> None:
        """Persist current settings back to .env file."""
        env_path = PROJECT_ROOT / ".env"
        lines: list[str] = []
        for key, val in self.model_dump().items():
            if val is None:
                continue
            env_key = key.upper()
            if isinstance(val, bool):
                val = str(val).lower()
            lines.append(f"{env_key}={val}")
        env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


_settings: AppSettings | None = None


def get_settings(reload: bool = False) -> AppSettings:
    """Return singleton settings instance."""
    global _settings
    if _settings is None or reload:
        _settings = AppSettings()
    return _settings
