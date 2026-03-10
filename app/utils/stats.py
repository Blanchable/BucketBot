"""Statistical utility functions."""
from __future__ import annotations

import statistics
from typing import Sequence


def safe_median(values: Sequence[float]) -> float | None:
    clean = [v for v in values if v is not None]
    if not clean:
        return None
    return statistics.median(clean)


def safe_mean(values: Sequence[float]) -> float | None:
    clean = [v for v in values if v is not None]
    if not clean:
        return None
    return statistics.mean(clean)


def safe_stdev(values: Sequence[float]) -> float | None:
    clean = [v for v in values if v is not None]
    if len(clean) < 2:
        return None
    return statistics.stdev(clean)


def price_band_width(prices: Sequence[float]) -> float | None:
    clean = [p for p in prices if p is not None]
    if not clean:
        return None
    return max(clean) - min(clean)


def time_band_seconds(timestamps: Sequence[float]) -> float | None:
    """Calculate the time span given a list of epoch timestamps."""
    clean = [t for t in timestamps if t is not None]
    if not clean:
        return None
    return max(clean) - min(clean)
