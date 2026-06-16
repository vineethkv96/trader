import logging
from datetime import datetime, timedelta
import pandas as pd

import config
from kite_client import KiteClient

try:
    import yfinance as yf
    _HAS_YFINANCE = True
except ImportError:
    _HAS_YFINANCE = False

logger = logging.getLogger(__name__)


class DataFeed:
    """Fetch OHLCV historical data and live quotes from Kite."""

    def __init__(self, kite_client: KiteClient):
        self.kite = kite_client

    def _build_symbol(self, symbol: str) -> str:
        """Return full exchange:symbol string, e.g. NSE:RELIANCE."""
        return f"{config.EXCHANGE}:{symbol}"

    # ── Live Data ─────────────────────────────────────────────────────

    def get_ltp(self, symbols: list[str]) -> dict[str, float]:
        """Get last traded price for given symbols.

        Returns dict like {'RELIANCE': 2510.45, ...}
        """
        kite_symbols = [self._build_symbol(s) for s in symbols]
        try:
            resp = self.kite.ltp(kite_symbols)
        except Exception:
            logger.exception("LTP fetch failed for %s", symbols)
            return {}
        return {
            s: resp[ks]["last_price"]
            for s, ks in zip(symbols, kite_symbols)
            if ks in resp
        }

    def get_quotes(self, symbols: list[str]) -> dict:
        """Get full quote data for given symbols."""
        kite_symbols = [self._build_symbol(s) for s in symbols]
        try:
            return self.kite.quote(kite_symbols)
        except Exception:
            logger.exception("Quote fetch failed for %s", symbols)
            return {}

    # ── Historical Data ────────────────────────────────────────────────

    def get_historical(
        self,
        symbol: str,
        from_date: str,
        to_date: str,
        interval: str = "5minute",
    ) -> pd.DataFrame:
        """Fetch historical OHLCV data and return a DataFrame.

        Parameters
        ----------
        symbol : str
            Plain symbol like 'RELIANCE'.
        from_date, to_date : str
            ISO format 'YYYY-MM-DD HH:MM:SS' or 'YYYY-MM-DD'.
        interval : str
            One of 'minute', '3minute', '5minute', '10minute', '15minute',
            '30minute', '60minute', 'day'.
        """
        token = config.get_symbol_token(symbol)
        try:
            raw = self.kite.historical_data(
                token,
                from_date,
                to_date,
                interval,
            )
        except Exception:
            logger.exception("Historical fetch failed for %s", symbol)
            return pd.DataFrame()

        df = pd.DataFrame(raw)
        if df.empty:
            return df
        df["date"] = pd.to_datetime(df["date"])
        df.set_index("date", inplace=True)
        df.rename(
            columns={
                "open": "open",
                "high": "high",
                "low": "low",
                "close": "close",
                "volume": "volume",
            },
            inplace=True,
        )
        return df[["open", "high", "low", "close", "volume"]]

    def get_historical_for_strategy(
        self,
        symbol: str,
    ) -> pd.DataFrame:
        """Fetch enough historical bars for RSI(14) + SMA(20) calculation.

        Returns daily candles covering config.HISTORICAL_DAYS lookback.
        """
        to_date = datetime.now().strftime("%Y-%m-%d")
        from_date = (
            datetime.now() - timedelta(days=config.HISTORICAL_DAYS + 60)
        ).strftime("%Y-%m-%d")
        return self.get_historical(symbol, from_date, to_date, interval="day")

    def get_historical_for_intraday(
        self,
        symbol: str,
    ) -> pd.DataFrame:
        """Fetch 5-minute intraday candles for the current session."""
        today = datetime.now().strftime("%Y-%m-%d")
        return self.get_historical(
            symbol,
            f"{today} 09:00:00",
            f"{today} 15:30:00",
            interval="5minute",
        )

    # ── Batch ──────────────────────────────────────────────────────────

    def get_batch_ltp(self) -> dict[str, float]:
        """Get LTP for all symbols in the universe."""
        symbols = list(config.STOCK_UNIVERSE.keys())
        return self.get_ltp(symbols)

    def get_batch_daily(self) -> dict[str, pd.DataFrame]:
        """Fetch daily data for all symbols in the universe."""
        result = {}
        for symbol in config.STOCK_UNIVERSE:
            df = self.get_historical_for_strategy(symbol)
            if not df.empty:
                result[symbol] = df
        return result


# ── Yahoo Finance Data Feed (Free Alternative) ──────────────────────────

YAHOO_SUFFIX = ".NS"  # NSE suffix for Yahoo Finance


class YahooDataFeed:
    """Free daily-candle data feed using yfinance (no Kite API required).

    Mirrors the subset of DataFeed's interface that strategy.py and
    backtest.py use: get_historical, get_historical_for_strategy,
    get_batch_daily. Intraday and live-quote methods are not supported
    by yfinance for NSE stocks reliably, so this feed is for daily/swing
    strategies and backtesting only.
    """

    def __init__(self):
        if not _HAS_YFINANCE:
            raise ImportError(
                "yfinance is not installed. Run: pip install yfinance"
            )

    @staticmethod
    def _yahoo_symbol(symbol: str) -> str:
        return f"{symbol}{YAHOO_SUFFIX}"

    def get_historical(
        self,
        symbol: str,
        from_date: str,
        to_date: str,
        interval: str = "1d",
    ) -> pd.DataFrame:
        """Fetch historical OHLCV data from Yahoo Finance.

        Parameters mirror DataFeed.get_historical but `interval` accepts
        yfinance values: 1d, 5d, 1mo, etc. (defaults to 1d).
        """
        ticker = yf.Ticker(self._yahoo_symbol(symbol))
        try:
            df = ticker.history(
                start=from_date,
                end=to_date,
                interval=interval,
                auto_adjust=False,
            )
        except Exception:
            logger.exception("Yahoo historical fetch failed for %s", symbol)
            return pd.DataFrame()

        if df.empty:
            return df

        # yfinance returns a DatetimeIndex; flatten multi-level columns if any
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        df = df[["Open", "High", "Low", "Close", "Volume"]].copy()
        df.rename(
            columns={
                "Open": "open",
                "High": "high",
                "Low": "low",
                "Close": "close",
                "Volume": "volume",
            },
            inplace=True,
        )
        return df

    def get_historical_for_strategy(self, symbol: str) -> pd.DataFrame:
        """Fetch enough daily bars for RSI(14) + SMA(20) calculation.

        Returns daily candles covering config.HISTORICAL_DAYS lookback,
        padded by ~60 calendar days for the warmup of the SMA.
        """
        to_date = datetime.now().strftime("%Y-%m-%d")
        from_date = (
            datetime.now() - timedelta(days=config.HISTORICAL_DAYS + 90)
        ).strftime("%Y-%m-%d")
        return self.get_historical(symbol, from_date, to_date, interval="1d")

    def get_historical_for_intraday(
        self, symbol: str
    ) -> pd.DataFrame:
        """Not supported by yfinance for NSE. Returns empty DataFrame."""
        logger.warning(
            "Intraday data not available via YahooDataFeed for %s", symbol
        )
        return pd.DataFrame()

    def get_batch_daily(self) -> dict[str, pd.DataFrame]:
        """Fetch daily data for all symbols in the universe."""
        result = {}
        for symbol in config.STOCK_UNIVERSE:
            df = self.get_historical_for_strategy(symbol)
            if not df.empty:
                result[symbol] = df
        return result
