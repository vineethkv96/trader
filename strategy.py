import logging
from dataclasses import dataclass

import pandas as pd

import config
from data_feed import DataFeed
from indicators import Indicators, SIGNAL_BUY, SIGNAL_SELL, SIGNAL_HOLD

logger = logging.getLogger(__name__)


@dataclass
class TradeSignal:
    symbol: str
    action: str  # BUY / SELL
    price: float
    rsi: float
    sma: float
    timestamp: str = ""


class Strategy:
    """Scan the stock universe, apply RSI+SMA filters, generate signals."""

    def __init__(self, data_feed: DataFeed):
        self.data_feed = data_feed

    def scan(self) -> list[TradeSignal]:
        """Run a full scan of the universe and return actionable signals.

        Returns only signals where we are not already in a position (the
        caller — main.py — will filter against open positions before placing
        orders).
        """
        signals: list[TradeSignal] = []
        symbols = list(config.STOCK_UNIVERSE.keys())

        if config.TRADING_MODE == "intraday":
            data_map = self._fetch_intraday_data(symbols)
        else:
            data_map = self._fetch_daily_data(symbols)

        for symbol, df in data_map.items():
            signal = self._evaluate(symbol, df)
            if signal and signal.action != SIGNAL_HOLD:
                signals.append(signal)

        logger.info(
            "Scan complete: %d signals found across %d symbols.",
            len(signals),
            len(symbols),
        )
        return signals

    def _fetch_daily_data(self, symbols: list[str]) -> dict:
        """Fetch daily OHLCV for all symbols."""
        return self.data_feed.get_batch_daily()

    def _fetch_intraday_data(self, symbols: list[str]) -> dict:
        """Fetch intraday 5-minute bars for all symbols."""
        result = {}
        for symbol in symbols:
            df = self.data_feed.get_historical_for_intraday(symbol)
            if not df.empty:
                result[symbol] = df
        return result

    def _evaluate(self, symbol: str, df) -> TradeSignal | None:
        """Compute RSI and SMA, return a TradeSignal if actionable."""
        if df.empty:
            return None

        action = Indicators.generate_signal(df)
        if action == SIGNAL_HOLD:
            return None

        rsi = Indicators.rsi(df).iloc[-1]
        sma = Indicators.sma(df).iloc[-1]
        price = df["close"].iloc[-1]

        return TradeSignal(
            symbol=symbol,
            action=action,
            price=price,
            rsi=rsi,
            sma=sma,
        )

    def get_exit_signal(
        self, symbol: str, df, entry_price: float
    ) -> str:
        """For swing mode: return SELL if price crosses trailing stop or
        RSI crosses below 50."""
        if df.empty:
            return SIGNAL_HOLD

        rsi = Indicators.rsi(df).iloc[-1]
        close = df["close"].iloc[-1]
        highest = Indicators.highest_since_entry(df, 0)
        stop_price = Indicators.trailing_stop_price(entry_price, highest)

        if pd.isna(rsi):
            return SIGNAL_HOLD

        if close <= stop_price:
            logger.info(
                "%s hit trailing stop: close=%.2f stop=%.2f",
                symbol,
                close,
                stop_price,
            )
            return SIGNAL_SELL

        # Momentum exit: RSI falls below 50 after being overbought
        if rsi < 50:
            logger.info(
                "%s RSI crossed below 50 (%.2f) — exit signal",
                symbol,
                rsi,
            )
            return SIGNAL_SELL

        return SIGNAL_HOLD
