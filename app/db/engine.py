"""Database engine initialization, session management, and safe migrations."""
from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Generator

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import Session, sessionmaker

from app.config.settings import get_settings
from app.db.models import Base

logger = logging.getLogger(__name__)

_engine = None
_SessionLocal = None


def get_engine():
    global _engine
    if _engine is None:
        settings = get_settings()
        db_url = f"sqlite:///{settings.db_path}"
        _engine = create_engine(db_url, echo=False, pool_pre_ping=True)

        @event.listens_for(_engine, "connect")
        def _set_sqlite_pragma(dbapi_conn, connection_record):
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return _engine


def get_session_factory() -> sessionmaker:
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(bind=get_engine(), expire_on_commit=False)
    return _SessionLocal


def _safe_add_column(conn, table: str, column: str, col_type: str, default: str | None = None) -> None:
    """Add a column to an existing table if it does not already exist."""
    result = conn.execute(text(f"PRAGMA table_info({table})"))
    existing = {row[1] for row in result.fetchall()}
    if column not in existing:
        ddl = f"ALTER TABLE {table} ADD COLUMN {column} {col_type}"
        if default is not None:
            ddl += f" DEFAULT {default}"
        conn.execute(text(ddl))
        logger.info("Migration: added column %s.%s", table, column)


def _run_migrations(engine) -> None:
    """
    Lightweight idempotent migrations for existing SQLite databases.
    Runs after create_all so new installs already have everything;
    this only patches pre-existing DBs that are missing new schema.
    """
    insp = inspect(engine)
    existing_tables = set(insp.get_table_names())

    with engine.begin() as conn:
        # -- wallets: new columns for auto-discovery --
        if "wallets" in existing_tables:
            _safe_add_column(conn, "wallets", "auto_discovered", "BOOLEAN", "0")
            _safe_add_column(conn, "wallets", "discovery_source", "VARCHAR(256)", "NULL")
            _safe_add_column(conn, "wallets", "last_profile_refresh_at", "DATETIME", "NULL")

    logger.info("Safe migrations complete")


def init_db() -> None:
    """Create all tables if they don't exist, then run safe migrations."""
    engine = get_engine()
    Base.metadata.create_all(engine)
    _run_migrations(engine)
    logger.info("Database initialized at %s", get_settings().db_path)


@contextmanager
def get_db() -> Generator[Session, None, None]:
    """Yield a transactional DB session."""
    factory = get_session_factory()
    session = factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
