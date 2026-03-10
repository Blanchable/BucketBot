"""Time and date utility functions."""
from __future__ import annotations

from datetime import datetime, timezone, timedelta


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def seconds_ago(dt: datetime | None) -> float | None:
    if dt is None:
        return None
    now = utcnow()
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return (now - dt).total_seconds()


def days_ago(dt: datetime | None) -> float | None:
    secs = seconds_ago(dt)
    if secs is None:
        return None
    return secs / 86400.0


def fmt_ts(dt: datetime | None, fmt: str = "%Y-%m-%d %H:%M:%S") -> str:
    if dt is None:
        return "—"
    return dt.strftime(fmt)


def fmt_age(dt: datetime | None) -> str:
    d = days_ago(dt)
    if d is None:
        return "—"
    if d < 1:
        hours = d * 24
        if hours < 1:
            return f"{int(hours * 60)}m"
        return f"{hours:.1f}h"
    if d < 30:
        return f"{d:.0f}d"
    return f"{d / 30:.1f}mo"


def parse_iso(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        s = s.replace("Z", "+00:00")
        return datetime.fromisoformat(s)
    except (ValueError, TypeError):
        return None
