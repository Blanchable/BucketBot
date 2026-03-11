"""SQLAlchemy ORM models for Wallet Basket Signal Bot."""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean, Column, DateTime, Float, ForeignKey, Index, Integer, String, Text,
    UniqueConstraint, func,
)
from sqlalchemy.orm import DeclarativeBase, relationship


class Base(DeclarativeBase):
    pass


class Market(Base):
    __tablename__ = "markets"

    id = Column(Integer, primary_key=True, autoincrement=True)
    condition_id = Column(String(256), unique=True, nullable=False, index=True)
    market_slug = Column(String(512), nullable=True)
    event_slug = Column(String(512), nullable=True)
    title = Column(String(1024), nullable=False)
    topic = Column(String(128), nullable=True, index=True)
    active = Column(Boolean, default=True, index=True)
    closed = Column(Boolean, default=False)
    yes_token_id = Column(String(256), nullable=True)
    no_token_id = Column(String(256), nullable=True)
    end_date = Column(DateTime, nullable=True)
    last_seen_at = Column(DateTime, default=func.now())
    metadata_json = Column(Text, nullable=True)

    prices = relationship("MarketPrice", back_populates="market", cascade="all, delete-orphan")
    trades = relationship("WalletTrade", back_populates="market")
    signals = relationship("Signal", back_populates="market")


class MarketPrice(Base):
    __tablename__ = "market_prices"

    id = Column(Integer, primary_key=True, autoincrement=True)
    market_id = Column(Integer, ForeignKey("markets.id"), nullable=False, index=True)
    timestamp = Column(DateTime, default=func.now(), index=True)
    best_yes_bid = Column(Float, nullable=True)
    best_yes_ask = Column(Float, nullable=True)
    best_no_bid = Column(Float, nullable=True)
    best_no_ask = Column(Float, nullable=True)
    spread_yes = Column(Float, nullable=True)
    spread_no = Column(Float, nullable=True)
    mid_yes = Column(Float, nullable=True)
    mid_no = Column(Float, nullable=True)
    depth_snapshot_json = Column(Text, nullable=True)

    market = relationship("Market", back_populates="prices")


class Wallet(Base):
    __tablename__ = "wallets"

    id = Column(Integer, primary_key=True, autoincrement=True)
    wallet_address = Column(String(256), nullable=False)
    normalized_wallet = Column(String(256), unique=True, nullable=False, index=True)
    first_seen_at = Column(DateTime, default=func.now())
    first_trade_at = Column(DateTime, nullable=True)
    last_trade_at = Column(DateTime, nullable=True)
    # Legacy field kept for backward compat; source of truth is now BasketMembership
    basket_topic = Column(String(128), nullable=True, index=True)
    is_active = Column(Boolean, default=True, index=True)
    is_bot_suspect = Column(Boolean, default=False)
    cluster_id = Column(String(128), nullable=True)
    notes = Column(Text, nullable=True)
    auto_discovered = Column(Boolean, default=False)
    discovery_source = Column(String(256), nullable=True)
    last_profile_refresh_at = Column(DateTime, nullable=True)

    metrics = relationship("WalletMetric", back_populates="wallet", cascade="all, delete-orphan")
    trades = relationship("WalletTrade", back_populates="wallet", cascade="all, delete-orphan")
    memberships = relationship("BasketMembership", back_populates="wallet", cascade="all, delete-orphan")


class WalletMetric(Base):
    __tablename__ = "wallet_metrics"

    id = Column(Integer, primary_key=True, autoincrement=True)
    wallet_id = Column(Integer, ForeignKey("wallets.id"), nullable=False, index=True)
    calculated_at = Column(DateTime, default=func.now())
    trade_count_total = Column(Integer, default=0)
    trade_count_30d = Column(Integer, default=0)
    trade_count_7d = Column(Integer, default=0)
    avg_entry_quality_30d = Column(Float, nullable=True)
    avg_entry_quality_7d = Column(Float, nullable=True)
    win_proxy_30d = Column(Float, nullable=True)
    win_proxy_7d = Column(Float, nullable=True)
    specialization_score = Column(Float, nullable=True)
    trust_score = Column(Float, nullable=True)
    score_json = Column(Text, nullable=True)

    wallet = relationship("Wallet", back_populates="metrics")


class WalletTrade(Base):
    __tablename__ = "wallet_trades"

    id = Column(Integer, primary_key=True, autoincrement=True)
    wallet_id = Column(Integer, ForeignKey("wallets.id"), nullable=False, index=True)
    market_id = Column(Integer, ForeignKey("markets.id"), nullable=True, index=True)
    timestamp = Column(DateTime, nullable=False, index=True)
    side = Column(String(16), nullable=False)
    outcome = Column(String(16), nullable=True)
    price = Column(Float, nullable=True)
    size = Column(Float, nullable=True)
    transaction_hash = Column(String(256), nullable=True, unique=True)
    raw_json = Column(Text, nullable=True)

    wallet = relationship("Wallet", back_populates="trades")
    market = relationship("Market", back_populates="trades")

    __table_args__ = (
        Index("ix_wallet_trades_wallet_market", "wallet_id", "market_id"),
    )


class BasketSnapshot(Base):
    __tablename__ = "basket_snapshots"

    id = Column(Integer, primary_key=True, autoincrement=True)
    topic = Column(String(128), nullable=False, index=True)
    market_id = Column(Integer, ForeignKey("markets.id"), nullable=False, index=True)
    snapshot_time = Column(DateTime, default=func.now(), index=True)
    independent_wallet_count = Column(Integer, default=0)
    yes_count = Column(Integer, default=0)
    no_count = Column(Integer, default=0)
    yes_pct = Column(Float, default=0.0)
    no_pct = Column(Float, default=0.0)
    median_entry_yes = Column(Float, nullable=True)
    median_entry_no = Column(Float, nullable=True)
    price_band_width = Column(Float, nullable=True)
    time_band_seconds = Column(Float, nullable=True)
    cluster_adjustment_count = Column(Integer, default=0)
    cooked_flag = Column(Boolean, default=False)
    signal_candidate_flag = Column(Boolean, default=False)
    snapshot_json = Column(Text, nullable=True)


class Signal(Base):
    __tablename__ = "signals"

    id = Column(Integer, primary_key=True, autoincrement=True)
    topic = Column(String(128), nullable=False, index=True)
    market_id = Column(Integer, ForeignKey("markets.id"), nullable=False, index=True)
    created_at = Column(DateTime, default=func.now(), index=True)
    direction = Column(String(16), nullable=False)
    confidence = Column(Float, nullable=True)
    trigger_reason = Column(String(512), nullable=True)
    basket_pct = Column(Float, nullable=True)
    wallet_count = Column(Integer, nullable=True)
    cluster_count = Column(Integer, nullable=True)
    price_band_width = Column(Float, nullable=True)
    time_band_seconds = Column(Float, nullable=True)
    current_price = Column(Float, nullable=True)
    median_basket_entry = Column(Float, nullable=True)
    cooked_delta = Column(Float, nullable=True)
    spread_at_trigger = Column(Float, nullable=True)
    signal_status = Column(String(32), default="active", index=True)
    metadata_json = Column(Text, nullable=True)

    market = relationship("Market", back_populates="signals")
    paper_orders = relationship("PaperOrder", back_populates="signal")


class PaperOrder(Base):
    __tablename__ = "paper_orders"

    id = Column(Integer, primary_key=True, autoincrement=True)
    signal_id = Column(Integer, ForeignKey("signals.id"), nullable=True, index=True)
    market_id = Column(Integer, ForeignKey("markets.id"), nullable=False)
    created_at = Column(DateTime, default=func.now())
    side = Column(String(16), nullable=False)
    outcome = Column(String(16), nullable=True)
    requested_price = Column(Float, nullable=True)
    simulated_fill_price = Column(Float, nullable=True)
    size = Column(Float, nullable=True)
    status = Column(String(32), default="pending")
    notes = Column(Text, nullable=True)

    signal = relationship("Signal", back_populates="paper_orders")


class PaperPosition(Base):
    __tablename__ = "paper_positions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    market_id = Column(Integer, ForeignKey("markets.id"), nullable=False, index=True)
    opened_at = Column(DateTime, default=func.now())
    closed_at = Column(DateTime, nullable=True)
    direction = Column(String(16), nullable=False)
    entry_price = Column(Float, nullable=False)
    exit_price = Column(Float, nullable=True)
    size = Column(Float, nullable=False)
    pnl = Column(Float, nullable=True)
    status = Column(String(32), default="open", index=True)
    metadata_json = Column(Text, nullable=True)


class LiveOrder(Base):
    __tablename__ = "live_orders"

    id = Column(Integer, primary_key=True, autoincrement=True)
    signal_id = Column(Integer, ForeignKey("signals.id"), nullable=True, index=True)
    market_id = Column(Integer, ForeignKey("markets.id"), nullable=False, index=True)
    exchange_order_id = Column(String(512), nullable=True, unique=True, index=True)
    client_order_id = Column(String(256), nullable=True)
    token_id = Column(String(256), nullable=False)
    side = Column(String(16), nullable=False)
    price = Column(Float, nullable=False)
    size = Column(Float, nullable=False)
    order_type = Column(String(16), default="GTC")
    status = Column(String(32), default="pending", index=True)
    created_at = Column(DateTime, default=func.now(), index=True)
    updated_at = Column(DateTime, default=func.now(), onupdate=func.now())
    filled_at = Column(DateTime, nullable=True)
    cancelled_at = Column(DateTime, nullable=True)
    avg_fill_price = Column(Float, nullable=True)
    filled_size = Column(Float, default=0.0)
    remaining_size = Column(Float, nullable=True)
    raw_request_json = Column(Text, nullable=True)
    raw_response_json = Column(Text, nullable=True)
    notes = Column(Text, nullable=True)


class LiveFill(Base):
    __tablename__ = "live_fills"

    id = Column(Integer, primary_key=True, autoincrement=True)
    live_order_id = Column(Integer, ForeignKey("live_orders.id"), nullable=False, index=True)
    market_id = Column(Integer, ForeignKey("markets.id"), nullable=False)
    trade_id = Column(String(256), nullable=True, unique=True)
    token_id = Column(String(256), nullable=True)
    side = Column(String(16), nullable=False)
    price = Column(Float, nullable=False)
    size = Column(Float, nullable=False)
    fee = Column(Float, nullable=True)
    timestamp = Column(DateTime, default=func.now(), index=True)
    raw_json = Column(Text, nullable=True)


class LivePosition(Base):
    __tablename__ = "live_positions"

    id = Column(Integer, primary_key=True, autoincrement=True)
    market_id = Column(Integer, ForeignKey("markets.id"), nullable=False, index=True)
    token_id = Column(String(256), nullable=False)
    direction = Column(String(16), nullable=False)
    opened_at = Column(DateTime, default=func.now())
    closed_at = Column(DateTime, nullable=True)
    entry_price = Column(Float, nullable=False)
    exit_price = Column(Float, nullable=True)
    size = Column(Float, nullable=False)
    realized_pnl = Column(Float, nullable=True)
    status = Column(String(32), default="open", index=True)
    entry_order_id = Column(Integer, ForeignKey("live_orders.id"), nullable=True)
    exit_order_id = Column(Integer, ForeignKey("live_orders.id"), nullable=True)
    metadata_json = Column(Text, nullable=True)


class BasketMembership(Base):
    """
    Tracks whether a wallet is a candidate, accepted, rejected, or manual member
    of a topic basket.  Source of truth for basket composition.
    """
    __tablename__ = "basket_memberships"

    id = Column(Integer, primary_key=True, autoincrement=True)
    wallet_id = Column(Integer, ForeignKey("wallets.id"), nullable=False, index=True)
    topic = Column(String(128), nullable=False, index=True)
    status = Column(String(32), default="candidate", nullable=False, index=True)
    source = Column(String(32), default="auto", nullable=False)
    source_market_id = Column(Integer, ForeignKey("markets.id"), nullable=True)
    discovered_at = Column(DateTime, default=func.now())
    evaluated_at = Column(DateTime, nullable=True)
    accepted_at = Column(DateTime, nullable=True)
    rejected_at = Column(DateTime, nullable=True)
    rejection_reason = Column(String(512), nullable=True)
    membership_score = Column(Float, nullable=True)
    independent_cluster_key = Column(String(128), nullable=True)
    evidence_json = Column(Text, nullable=True)

    wallet = relationship("Wallet", back_populates="memberships")

    __table_args__ = (
        UniqueConstraint("wallet_id", "topic", name="uq_basket_membership_wallet_topic"),
        Index("ix_basket_membership_topic_status", "topic", "status"),
    )


class AppLog(Base):
    __tablename__ = "app_logs"

    id = Column(Integer, primary_key=True, autoincrement=True)
    timestamp = Column(DateTime, default=func.now(), index=True)
    level = Column(String(16), nullable=False, index=True)
    module = Column(String(256), nullable=True)
    message = Column(Text, nullable=True)
