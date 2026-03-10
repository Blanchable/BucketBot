"""WebSocket client for real-time Polymarket market data."""
from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Callable, Awaitable

import websockets

logger = logging.getLogger(__name__)

WS_URL = "wss://ws-subscriptions-clob.polymarket.com/ws/market"


class MarketWebSocket:
    """Manages WebSocket connection to Polymarket market streams."""

    def __init__(self, on_message: Callable[[dict[str, Any]], Awaitable[None]] | None = None):
        self._on_message = on_message
        self._ws = None
        self._subscribed_assets: set[str] = set()
        self._running = False
        self._reconnect_delay = 1.0
        self._max_reconnect_delay = 60.0
        self._task: asyncio.Task | None = None

    @property
    def is_connected(self) -> bool:
        return self._ws is not None and self._ws.open

    async def start(self, asset_ids: list[str]) -> None:
        """Start the WebSocket stream for given asset IDs."""
        self._subscribed_assets = set(asset_ids)
        self._running = True
        self._task = asyncio.create_task(self._run_loop())

    async def stop(self) -> None:
        """Gracefully stop the WebSocket connection."""
        self._running = False
        if self._ws:
            try:
                await self._ws.close()
            except Exception:
                pass
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
        logger.info("WebSocket stream stopped")

    async def update_subscriptions(self, asset_ids: list[str]) -> None:
        """Update subscription list. Reconnect if needed."""
        self._subscribed_assets = set(asset_ids)
        if self._ws and self._ws.open:
            try:
                msg = {"type": "subscribe", "assets_ids": list(self._subscribed_assets)}
                await self._ws.send(json.dumps(msg))
            except Exception as exc:
                logger.warning("Failed to update subscriptions: %s", exc)

    async def _run_loop(self) -> None:
        """Main connection loop with automatic reconnection."""
        delay = self._reconnect_delay
        while self._running:
            try:
                await self._connect_and_listen()
                delay = self._reconnect_delay
            except (websockets.ConnectionClosed, ConnectionError) as exc:
                logger.warning("WebSocket disconnected: %s, reconnecting in %.0fs", exc, delay)
            except asyncio.CancelledError:
                return
            except Exception as exc:
                logger.error("WebSocket error: %s, reconnecting in %.0fs", exc, delay)

            if self._running:
                await asyncio.sleep(delay)
                delay = min(delay * 2, self._max_reconnect_delay)

    async def _connect_and_listen(self) -> None:
        """Connect and process messages."""
        if not self._subscribed_assets:
            await asyncio.sleep(5)
            return

        async with websockets.connect(WS_URL, ping_interval=20, ping_timeout=10) as ws:
            self._ws = ws
            logger.info("WebSocket connected, subscribing to %d assets", len(self._subscribed_assets))

            sub_msg = {"type": "subscribe", "assets_ids": list(self._subscribed_assets)}
            await ws.send(json.dumps(sub_msg))

            async for raw_msg in ws:
                if not self._running:
                    break
                try:
                    data = json.loads(raw_msg)
                    if self._on_message:
                        await self._on_message(data)
                except json.JSONDecodeError:
                    logger.warning("WebSocket: invalid JSON received")
                except Exception as exc:
                    logger.error("WebSocket message handler error: %s", exc)
