import logging
import pandas as pd

import config

logger = logging.getLogger(__name__)

SIGNAL_BUY = "BUY"
SIGNAL_SELL = "SELL"
SIGNAL_HOLD = "HOLD"


class Indicators:
    """Calculate RSI, SMA and generate trade signals."""

    # ── RSI ────────────────────────────────────────────────────────────

    @staticmethod
    def rsi(df: pd.DataFrame, period: int = None) -> pd.Series:
        """Compute Wilder's RSI on the 'close' column.

        Returns a Series aligned with *df*. Uses pandas-ta where available;
        falls back to a manual implementation otherwise.
        """
        if period is None:
            period = config.RSI_PERIOD
        close = df["close"]
        if close.empty or len(close) < period + 1:
            return pd.Series(dtype=float)

        try:
            import pandas_ta as ta

            return ta.rsi(close, length=period)
        except ImportError:
            return Indicators._rsi_manual(close, period)

    @staticmethod
    def _rsi_manual(close: pd.Series, period: int) -> pd.Series:
        delta = close.diff()
        gain = delta.clip(lower=0)
        loss = (-delta).clip(lower=0)
        avg_gain = gain.ewm(alpha=1 / period, min_periods=period).mean()
        avg_loss = loss.ewm(alpha=1 / period, min_periods=period).mean()
        rs = avg_gain / avg_loss.replace(0, float("nan"))
        return 100 - (100 / (1 + rs))

    # ── SMA ────────────────────────────────────────────────────────────

    @staticmethod
    def sma(df: pd.DataFrame, period: int = None) -> pd.Series:
        """Simple Moving Average of 'close'."""
        if period is None:
            period = config.SMA_PERIOD
        return df["close"].rolling(window=period).mean()

    # ── Signal Generation ──────────────────────────────────────────────

    @staticmethod
    def generate_signal(df: pd.DataFrame) -> str:
        """Analyse the latest bar and return BUY / SELL / HOLD.

        BUY  — RSI < oversold AND price < 20-day SMA
        SELL — RSI > overbought AND price > 20-day SMA
        HOLD — otherwise
        """
        if df.empty or len(df) < max(config.RSI_PERIOD, config.SMA_PERIOD) + 1:
            logger.debug("Insufficient data for signal generation.")
            return SIGNAL_HOLD

        rsi_series = Indicators.rsi(df)
        sma_series = Indicators.sma(df)

        latest_rsi = rsi_series.iloc[-1]
        latest_sma = sma_series.iloc[-1]
        latest_close = df["close"].iloc[-1]

        if pd.isna(latest_rsi) or pd.isna(latest_sma):
            logger.debug("RSI or SMA is NaN — cannot generate signal.")
            return SIGNAL_HOLD

        if latest_rsi < config.RSI_OVERSOLD and latest_close < latest_sma:
            return SIGNAL_BUY

        if latest_rsi > config.RSI_OVERBOUGHT and latest_close > latest_sma:
            return SIGNAL_SELL

        return SIGNAL_HOLD

    # ── Trailing Stop ──────────────────────────────────────────────────

    @staticmethod
    def highest_since_entry(
        df: pd.DataFrame, entry_index: int
    ) -> float:
        """Highest close from *entry_index* to the last bar."""
        return df["high"].iloc[entry_index:].max()

    @staticmethod
    def trailing_stop_price(
        entry_price: float, highest_high: float
    ) -> float:
        """Return the trailing stop-loss price below the highest high."""
        return highest_high * (1 - config.TRAILING_STOP_PCT)
