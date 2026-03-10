"""Live trading execution adapter - placeholder for future implementation."""
from __future__ import annotations

import logging

from app.db.models import PaperPosition, Signal
from app.services.paper_execution_service import ExecutionInterface

logger = logging.getLogger(__name__)


class LiveExecutionService(ExecutionInterface):
    """
    Live execution adapter stub.
    Implements the same interface as PaperExecutionService so the signal engine
    can switch between paper and live with no code changes.
    """

    def __init__(self):
        logger.warning("LiveExecutionService initialized - NOT YET IMPLEMENTED")

    async def place_order(self, signal: Signal) -> int | None:
        logger.error("Live order placement is not implemented. Enable paper mode.")
        raise NotImplementedError("Live trading is not implemented in this MVP")

    async def cancel_order(self, order_id: int) -> bool:
        raise NotImplementedError("Live trading is not implemented in this MVP")

    async def check_exits(self) -> int:
        raise NotImplementedError("Live trading is not implemented in this MVP")

    async def get_open_positions(self) -> list[PaperPosition]:
        raise NotImplementedError("Live trading is not implemented in this MVP")
