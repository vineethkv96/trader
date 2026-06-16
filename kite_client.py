import time
import logging
from kiteconnect import KiteConnect, KiteTicker
from kiteconnect.exceptions import (
    TokenException,
    NetworkException,
    InputException,
    DataException,
    GeneralException,
)

import config

logger = logging.getLogger(__name__)


class KiteClient:
    """Wraps Kite Connect API with session management and rate-limit handling."""

    def __init__(self):
        self.api_key = config.API_KEY
        self.api_secret = config.API_SECRET
        self.access_token = config.ACCESS_TOKEN
        self.kite: KiteConnect | None = None
        self.ticker: KiteTicker | None = None
        self._max_retries = 5
        self._base_delay = 1.0  # seconds for exponential backoff

    # ── Initialisation ─────────────────────────────────────────────────

    def connect(self) -> KiteConnect:
        """Instantiate the KiteConnect object and set the access token."""
        if not self.api_key or not self.access_token:
            raise ValueError(
                "KITE_API_KEY and KITE_ACCESS_TOKEN must be set in .env"
            )
        self.kite = KiteConnect(api_key=self.api_key)
        self.kite.set_access_token(self.access_token)
        logger.info("KiteConnect session established.")
        return self.kite

    def get_kite(self) -> KiteConnect:
        """Return the KiteConnect instance, connecting if necessary."""
        if self.kite is None:
            self.connect()
        return self.kite

    # ── Token Management ───────────────────────────────────────────────

    def regenerate_access_token(self, request_token: str) -> str:
        """Exchange a one-time request_token for a long-lived access_token."""
        kite = KiteConnect(api_key=self.api_key)
        session_data = kite.generate_session(request_token, self.api_secret)
        self.access_token = session_data["access_token"]
        if self.kite:
            self.kite.set_access_token(self.access_token)
        logger.info("Access token regenerated.")
        return self.access_token

    # ── Rate-Limit Safe Call ───────────────────────────────────────────

    def _safe_call(self, func, *args, **kwargs):
        """Call a Kite API method with exponential backoff on 429 errors."""
        for attempt in range(self._max_retries):
            try:
                return func(*args, **kwargs)
            except GeneralException as e:
                if "429" in str(e) or "Too Many Requests" in str(e):
                    delay = self._base_delay * (2 ** attempt)
                    logger.warning(
                        "Rate limited (429) — retrying in %.1fs "
                        "(attempt %d/%d)",
                        delay,
                        attempt + 1,
                        self._max_retries,
                    )
                    time.sleep(delay)
                else:
                    raise
            except (NetworkException, TokenException) as e:
                delay = self._base_delay * (2 ** attempt)
                logger.warning(
                    "%s — retrying in %.1fs (attempt %d/%d)",
                    type(e).__name__,
                    delay,
                    attempt + 1,
                    self._max_retries,
                )
                time.sleep(delay)
        raise RuntimeError(f"API call failed after {self._max_retries} retries")

    # ── Convenience Methods ─────────────────────────────────────────────

    def ltp(self, symbols: list[str]) -> dict:
        """Get LTP for a list of instrument symbols like ['NSE:RELIANCE']."""
        return self._safe_call(self.get_kite().ltp, symbols)

    def quote(self, symbols: list[str]) -> dict:
        """Get full quote for a list of instrument symbols."""
        return self._safe_call(self.get_kite().quote, symbols)

    def historical_data(
        self,
        instrument_token: int,
        from_date: str,
        to_date: str,
        interval: str,
        continuous: bool = False,
        oi: bool = False,
    ):
        """Fetch historical OHLCV data with rate-limit protection."""
        return self._safe_call(
            self.get_kite().historical_data,
            instrument_token,
            from_date,
            to_date,
            interval,
            continuous,
            oi,
        )

    def place_order(self, **kwargs):
        """Place an order with rate-limit protection."""
        return self._safe_call(self.get_kite().place_order, **kwargs)

    def modify_order(self, **kwargs):
        """Modify an order with rate-limit protection."""
        return self._safe_call(self.get_kite().modify_order, **kwargs)

    def cancel_order(self, **kwargs):
        """Cancel an order with rate-limit protection."""
        return self._safe_call(self.get_kite().cancel_order, **kwargs)

    def orders(self):
        """Fetch today's order book."""
        return self._safe_call(self.get_kite().orders)

    def positions(self):
        """Fetch today's positions."""
        return self._safe_call(self.get_kite().positions)

    def holdings(self):
        """Fetch holdings (CNC positions carried forward)."""
        return self._safe_call(self.get_kite().holdings)

    def margins(self, segment: str | None = None):
        """Fetch available margins."""
        return self._safe_call(self.get_kite().margins, segment)

    # ── WebSocket Ticker ────────────────────────────────────────────────

    def get_ticker(self) -> KiteTicker:
        """Return a KiteTicker instance for real-time updates."""
        if self.ticker is None:
            api = self.get_kite()
            self.ticker = KiteTicker(
                api_key=self.api_key,
                access_token=self.access_token,
            )
        return self.ticker

    def subscribe(self, tokens: list[int]):
        """Subscribe to tick data for given instrument tokens."""
        ticker = self.get_ticker()
        ticker.subscribe(tokens)
        ticker.set_mode(ticker.MODE_FULL, tokens)
        logger.info("Subscribed to %d instruments.", len(tokens))

    def disconnect_ticker(self):
        """Cleanly close the WebSocket connection."""
        if self.ticker:
            self.ticker.close()
            self.ticker = None
            logger.info("WebSocket ticker disconnected.")
