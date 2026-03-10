"""Formatting helpers for UI display."""
from __future__ import annotations


def fmt_pct(v: float | None, decimals: int = 1) -> str:
    if v is None:
        return "—"
    return f"{v * 100:.{decimals}f}%"


def fmt_price(v: float | None, decimals: int = 4) -> str:
    if v is None:
        return "—"
    return f"{v:.{decimals}f}"


def fmt_usd(v: float | None, decimals: int = 2) -> str:
    if v is None:
        return "—"
    sign = "+" if v > 0 else ""
    return f"{sign}${v:.{decimals}f}"


def fmt_int(v: int | None) -> str:
    if v is None:
        return "—"
    return f"{v:,}"


def truncate_address(addr: str, n: int = 6) -> str:
    if len(addr) <= n * 2 + 2:
        return addr
    return f"{addr[:n+2]}...{addr[-n:]}"
