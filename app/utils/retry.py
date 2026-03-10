"""Retry helpers with exponential backoff."""
from __future__ import annotations

import asyncio
import logging
import functools
from typing import TypeVar, Callable, Any

logger = logging.getLogger(__name__)
T = TypeVar("T")


async def async_retry(
    coro_func: Callable[..., Any],
    *args: Any,
    max_attempts: int = 3,
    base_delay: float = 1.0,
    max_delay: float = 30.0,
    exceptions: tuple = (Exception,),
    **kwargs: Any,
) -> Any:
    """Call an async function with exponential backoff retries."""
    last_exc = None
    for attempt in range(1, max_attempts + 1):
        try:
            return await coro_func(*args, **kwargs)
        except exceptions as exc:
            last_exc = exc
            if attempt == max_attempts:
                logger.error("All %d attempts failed for %s: %s", max_attempts, coro_func.__name__, exc)
                raise
            delay = min(base_delay * (2 ** (attempt - 1)), max_delay)
            logger.warning(
                "Attempt %d/%d for %s failed (%s), retrying in %.1fs",
                attempt, max_attempts, coro_func.__name__, exc, delay,
            )
            await asyncio.sleep(delay)
    raise last_exc  # type: ignore
