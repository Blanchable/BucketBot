"""Client for Polymarket CLOB API - order book, price data, and authenticated trading."""
from __future__ import annotations

import json
import logging
from typing import Any

import httpx

from app.utils.retry import async_retry

logger = logging.getLogger(__name__)

CLOB_BASE_URL = "https://clob.polymarket.com"
POLYGON_CHAIN_ID = 137


class ClobClient:
    """Read-only CLOB client for order book data."""

    def __init__(self, timeout: float = 15.0):
        self._timeout = timeout

    async def fetch_order_book(self, token_id: str) -> dict[str, Any]:
        """Fetch the current order book for a token."""
        url = f"{CLOB_BASE_URL}/book"
        params = {"token_id": token_id}

        async def _do_request():
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.get(url, params=params)
                resp.raise_for_status()
                return resp.json()

        try:
            return await async_retry(_do_request, max_attempts=3, base_delay=1.0)
        except Exception as exc:
            logger.error("CLOB order book fetch failed for %s: %s", token_id, exc)
            return {}

    async def fetch_price(self, token_id: str) -> dict[str, Any]:
        """Fetch the current price info for a token."""
        url = f"{CLOB_BASE_URL}/price"
        params = {"token_id": token_id}

        async def _do_request():
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.get(url, params=params)
                resp.raise_for_status()
                return resp.json()

        try:
            return await async_retry(_do_request, max_attempts=2, base_delay=1.0)
        except Exception as exc:
            logger.warning("CLOB price fetch failed for %s: %s", token_id, exc)
            return {}

    async def fetch_midpoint(self, token_id: str) -> float | None:
        """Fetch the current midpoint for a token."""
        url = f"{CLOB_BASE_URL}/midpoint"
        params = {"token_id": token_id}

        async def _do_request():
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.get(url, params=params)
                resp.raise_for_status()
                return resp.json()

        try:
            data = await async_retry(_do_request, max_attempts=2, base_delay=1.0)
            mid = data.get("mid")
            return float(mid) if mid is not None else None
        except Exception as exc:
            logger.warning("CLOB midpoint fetch failed for %s: %s", token_id, exc)
            return None

    def parse_book(self, book: dict[str, Any]) -> dict[str, float | None]:
        """Parse order book into best bid/ask."""
        bids = book.get("bids", [])
        asks = book.get("asks", [])
        best_bid = float(bids[0]["price"]) if bids else None
        best_ask = float(asks[0]["price"]) if asks else None
        spread = (best_ask - best_bid) if (best_bid is not None and best_ask is not None) else None
        mid = ((best_bid + best_ask) / 2) if spread is not None else None
        return {"best_bid": best_bid, "best_ask": best_ask, "spread": spread, "mid": mid}


class AuthenticatedClobClient:
    """
    Authenticated wrapper around py-clob-client for live trading.

    Lazily initialises the underlying SDK client so the import only happens
    when live mode is actually requested.
    """

    def __init__(self):
        self._sdk_client = None
        self._initialized = False
        self._init_error: str | None = None

    @property
    def is_ready(self) -> bool:
        return self._initialized and self._sdk_client is not None

    @property
    def init_error(self) -> str | None:
        return self._init_error

    def initialize(self) -> bool:
        """
        Build and authenticate the py-clob-client ClobClient.
        Returns True on success.  Safe to call multiple times; will not
        re-derive API creds if the client is already initialised.
        """
        if self._initialized:
            return True

        from app.config.settings import get_settings
        settings = get_settings()

        if not settings.poly_private_key:
            self._init_error = "POLY_PRIVATE_KEY is not set"
            logger.error("AuthenticatedClobClient: %s", self._init_error)
            return False

        try:
            from py_clob_client.client import ClobClient as SdkClobClient

            kwargs: dict[str, Any] = {
                "key": settings.poly_private_key,
                "chain_id": POLYGON_CHAIN_ID,
            }
            if settings.poly_signature_type != 0:
                kwargs["signature_type"] = settings.poly_signature_type
            if settings.poly_funder_address:
                kwargs["funder"] = settings.poly_funder_address

            sdk = SdkClobClient(CLOB_BASE_URL, **kwargs)

            if settings.live_api_creds_present:
                from py_clob_client.clob_types import ApiCreds
                creds = ApiCreds(
                    api_key=settings.poly_api_key,
                    api_secret=settings.poly_api_secret,
                    api_passphrase=settings.poly_passphrase,
                )
                sdk.set_api_creds(creds)
                logger.info("AuthenticatedClobClient: using explicit API credentials")
            else:
                logger.info("AuthenticatedClobClient: deriving API credentials from private key")
                creds = sdk.create_or_derive_api_creds()
                sdk.set_api_creds(creds)
                logger.info(
                    "AuthenticatedClobClient: derived API key=%s...",
                    creds.api_key[:8] if creds.api_key else "NONE",
                )

            self._sdk_client = sdk
            self._initialized = True
            self._init_error = None
            logger.info("AuthenticatedClobClient: initialization successful")
            return True

        except ImportError:
            self._init_error = "py-clob-client package not installed"
            logger.error("AuthenticatedClobClient: %s", self._init_error)
            return False
        except Exception as exc:
            self._init_error = str(exc)
            logger.error("AuthenticatedClobClient: initialization failed: %s", exc)
            return False

    @property
    def sdk(self):
        """Direct access to the underlying SDK ClobClient (for advanced use)."""
        if not self._initialized or self._sdk_client is None:
            raise RuntimeError("AuthenticatedClobClient is not initialized")
        return self._sdk_client

    # ---- Order Management ----

    def create_and_post_order(
        self,
        token_id: str,
        price: float,
        size: float,
        side: str,
        order_type: str = "GTC",
        neg_risk: bool = False,
        tick_size: str = "0.01",
    ) -> dict[str, Any]:
        """
        Create, sign, and post a limit order.
        Returns the raw API response dict.
        """
        from py_clob_client.clob_types import OrderArgs, OrderType

        if side.upper() == "BUY":
            from py_clob_client.order_builder.constants import BUY as side_const
        else:
            from py_clob_client.order_builder.constants import SELL as side_const

        order_type_map = {
            "GTC": OrderType.GTC,
            "FOK": OrderType.FOK,
            "FAK": OrderType.FAK,
        }
        ot = order_type_map.get(order_type.upper(), OrderType.GTC)

        order_args = OrderArgs(
            token_id=token_id,
            price=price,
            size=size,
            side=side_const,
        )

        logger.info(
            "LIVE ORDER: creating %s %s @ %.4f x %.2f (type=%s, neg_risk=%s, tick=%s)",
            side, token_id[:16], price, size, order_type, neg_risk, tick_size,
        )

        signed = self.sdk.create_order(order_args)
        resp = self.sdk.post_order(signed, ot)

        logger.info("LIVE ORDER response: %s", json.dumps(resp, default=str)[:512])
        return resp

    def cancel_order(self, order_id: str) -> dict[str, Any]:
        """Cancel a single order by exchange order ID."""
        logger.info("LIVE CANCEL: order_id=%s", order_id)
        resp = self.sdk.cancel(order_id)
        logger.info("LIVE CANCEL response: %s", json.dumps(resp, default=str)[:512])
        return resp

    def cancel_all_orders(self) -> dict[str, Any]:
        """Cancel all open orders."""
        logger.warning("LIVE CANCEL ALL: cancelling all open orders")
        resp = self.sdk.cancel_all()
        logger.warning("LIVE CANCEL ALL response: %s", json.dumps(resp, default=str)[:512])
        return resp

    def get_order(self, order_id: str) -> dict[str, Any]:
        """Fetch a single order by ID."""
        return self.sdk.get_order(order_id)

    def get_open_orders(self) -> list[dict[str, Any]]:
        """Fetch all open orders for the authenticated account."""
        try:
            result = self.sdk.get_orders()
            if isinstance(result, list):
                return result
            return result if isinstance(result, list) else []
        except Exception as exc:
            logger.error("Failed to fetch open orders: %s", exc)
            return []

    def get_trades(self) -> list[dict[str, Any]]:
        """Fetch recent trades for the authenticated account."""
        try:
            result = self.sdk.get_trades()
            if isinstance(result, list):
                return result
            return result if isinstance(result, list) else []
        except Exception as exc:
            logger.error("Failed to fetch trades: %s", exc)
            return []

    # ---- Readiness Checks ----

    def test_connectivity(self) -> tuple[bool, str]:
        """
        Verify the authenticated client can reach the API.
        Returns (success, message).
        """
        if not self.is_ready:
            return False, self._init_error or "Client not initialized"

        try:
            self.sdk.get_orders()
            return True, "Connection successful"
        except Exception as exc:
            msg = f"Connectivity test failed: {exc}"
            logger.error(msg)
            return False, msg

    def get_account_address(self) -> str | None:
        """Return the wallet/funder address used by the client."""
        from app.config.settings import get_settings
        settings = get_settings()
        if settings.poly_funder_address:
            return settings.poly_funder_address
        if self._sdk_client:
            try:
                return self._sdk_client.get_address()
            except Exception:
                pass
        return None


_auth_client: AuthenticatedClobClient | None = None


def get_authenticated_clob_client() -> AuthenticatedClobClient:
    """Return singleton AuthenticatedClobClient instance."""
    global _auth_client
    if _auth_client is None:
        _auth_client = AuthenticatedClobClient()
    return _auth_client


def reset_authenticated_clob_client() -> None:
    """Discard the current singleton so the next call re-initializes with fresh settings."""
    global _auth_client
    if _auth_client is not None:
        logger.info("AuthenticatedClobClient: singleton reset (credentials changed)")
    _auth_client = None
