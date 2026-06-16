import logging
from datetime import datetime, timedelta

import pandas as pd
import numpy as np

from config import (
    BACKTEST_START_DATE,
    BACKTEST_END_DATE,
    BACKTEST_INITIAL_CAPITAL,
    RSI_PERIOD,
    RSI_OVERSOLD,
    RSI_OVERBOUGHT,
    SMA_PERIOD,
    MAX_POSITIONS,
    MIN_TRADE_VALUE,
    MAX_TRADE_VALUE,
    STOCK_UNIVERSE,
    TOTAL_CAPITAL,
    MAX_RISK_PER_TRADE,
)

logger = logging.getLogger(__name__)

SIGNAL_BUY = "BUY"
SIGNAL_SELL = "SELL"
SIGNAL_HOLD = "HOLD"


def rsi(close: pd.Series, period: int = RSI_PERIOD) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0)
    loss = (-delta).clip(lower=0)
    avg_gain = gain.ewm(alpha=1 / period, min_periods=period).mean()
    avg_loss = loss.ewm(alpha=1 / period, min_periods=period).mean()
    rs = avg_gain / avg_loss.replace(0, float("nan"))
    return 100 - (100 / (1 + rs))


def sma(close: pd.Series, period: int = SMA_PERIOD) -> pd.Series:
    return close.rolling(window=period).mean()


def generate_signal(df: pd.DataFrame) -> str:
    close = df["close"]
    rsi_vals = rsi(close)
    sma_vals = sma(close)

    latest_rsi = rsi_vals.iloc[-1]
    latest_sma = sma_vals.iloc[-1]
    latest_close = close.iloc[-1]

    if pd.isna(latest_rsi) or pd.isna(latest_sma):
        return SIGNAL_HOLD

    if latest_rsi < RSI_OVERSOLD and latest_close < latest_sma:
        return SIGNAL_BUY
    if latest_rsi > RSI_OVERBOUGHT and latest_close > latest_sma:
        return SIGNAL_SELL
    return SIGNAL_HOLD


def load_dummy_data(
    symbols: list[str],
    start: str,
    end: str,
) -> dict[str, pd.DataFrame]:
    """Generate synthetic OHLCV for backtesting when Kite data isn't available.

    This creates random-walk price data with mean-reverting tendencies.
    """
    date_range = pd.bdate_range(start=start, end=end)
    np.random.seed(42)
    result = {}
    for symbol in symbols:
        n = len(date_range)
        base = np.random.uniform(200, 3000)
        noise = np.random.randn(n).cumsum() * base * 0.02
        close = base + noise
        close = np.abs(close)  # Prices can't be negative
        high = close + np.abs(np.random.randn(n)) * base * 0.005
        low = close - np.abs(np.random.randn(n)) * base * 0.005
        open_ = low + np.random.rand(n) * (high - low)
        volume = np.random.randint(100000, 5000000, n)

        df = pd.DataFrame({
            "open": open_,
            "high": high,
            "low": low,
            "close": close,
            "volume": volume,
        }, index=date_range)
        result[symbol] = df
    return result


class Backtest:
    def __init__(self, data: dict[str, pd.DataFrame]):
        self.data = data
        self.capital = BACKTEST_INITIAL_CAPITAL
        self.positions: dict[str, dict] = {}
        self.trades: list[dict] = []
        self.pnl_curve: list[float] = [self.capital]

    def run(self):
        date_range = sorted({
            d for df in self.data.values() for d in df.index
        })
        logger.info(
            "Backtest: %s → %s (%d trading days)",
            date_range[0].date(),
            date_range[-1].date(),
            len(date_range),
        )

        for date in date_range:
            self._step(date)

        self._close_all(date_range[-1])
        self._report()

    def _step(self, date):
        for symbol, df in self.data.items():
            df_slice = df.loc[:date]
            if len(df_slice) < RSI_PERIOD + 1:
                continue

            # Check trailing stops on existing positions
            if symbol in self.positions:
                self._check_stop(date, df_slice, symbol)

            signal = generate_signal(df_slice)
            price = df_slice["close"].iloc[-1]

            if signal == SIGNAL_BUY and symbol not in self.positions:
                self._enter(symbol, price, date)
            elif signal == SIGNAL_SELL and symbol in self.positions:
                self._exit(symbol, price, date, "signal")

    def _enter(self, symbol: str, price: float, date):
        if len(self.positions) >= MAX_POSITIONS:
            return
        trade_value = min(MAX_TRADE_VALUE, self.capital * 0.1)
        if trade_value < MIN_TRADE_VALUE:
            return
        qty = max(1, int(trade_value / price))
        stop_loss = price * (1 - MAX_RISK_PER_TRADE)
        self.positions[symbol] = {
            "entry_price": price,
            "quantity": qty,
            "entry_date": date,
            "stop_loss": stop_loss,
            "highest_high": price,
        }

    def _exit(self, symbol: str, price: float, date, reason: str = "signal"):
        if symbol not in self.positions:
            return
        pos = self.positions.pop(symbol)
        pnl = (price - pos["entry_price"]) * pos["quantity"]
        self.capital += pnl
        self.pnl_curve.append(self.capital)
        self.trades.append({
            "symbol": symbol,
            "entry_date": pos["entry_date"],
            "exit_date": date,
            "entry_price": pos["entry_price"],
            "exit_price": price,
            "quantity": pos["quantity"],
            "pnl": pnl,
            "reason": reason,
        })

    def _check_stop(self, date, df_slice, symbol):
        pos = self.positions[symbol]
        high = df_slice["high"].iloc[-1]
        low = df_slice["low"].iloc[-1]
        if high > pos["highest_high"]:
            pos["highest_high"] = high
            pos["stop_loss"] = pos["highest_high"] * (1 - 0.04)
        if low <= pos["stop_loss"]:
            self._exit(symbol, pos["stop_loss"], date, "stop_loss")

    def _close_all(self, date):
        for symbol in list(self.positions.keys()):
            df = self.data[symbol].loc[:date]
            if not df.empty:
                self._exit(symbol, df["close"].iloc[-1], date, "end_of_period")

    def _report(self):
        trades_df = pd.DataFrame(self.trades)
        if trades_df.empty:
            logger.info("No trades executed.")
            return

        total_pnl = trades_df["pnl"].sum()
        win_rate = (trades_df["pnl"] > 0).mean() * 100
        winners = trades_df[trades_df["pnl"] > 0]
        losers = trades_df[trades_df["pnl"] <= 0]
        avg_win = winners["pnl"].mean() if not winners.empty else 0
        avg_loss = losers["pnl"].mean() if not losers.empty else 0

        # Compute max drawdown from pnl_curve
        curve = pd.Series(self.pnl_curve)
        peak = curve.expanding().max()
        drawdown = ((curve - peak) / peak)
        max_dd = drawdown.min()

        print("\n" + "=" * 55)
        print("  BACKTEST RESULTS")
        print("=" * 55)
        print(f"  Period:         {BACKTEST_START_DATE} → {BACKTEST_END_DATE}")
        print(f"  Total Trades:   {len(trades_df)}")
        print(f"  Win Rate:       {win_rate:.1f}%")
        print(f"  Avg Win:        ₹{avg_win:+,.2f}")
        print(f"  Avg Loss:       ₹{avg_loss:+,.2f}")
        print(f"  Total P&L:      ₹{total_pnl:+,.2f}")
        print(f"  Final Capital:  ₹{self.capital:,.2f}")
        print(f"  Max Drawdown:   {max_dd:.1%}")
        print(f"  Return:         {(self.capital / BACKTEST_INITIAL_CAPITAL - 1) * 100:+.2f}%")
        print("=" * 55)

        # Show recent trades
        print("\nLast 10 Trades:")
        print(trades_df.tail(10).to_string(index=False))


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        datefmt="%H:%M:%S",
    )

    logger.info("Loading historical data...")
    symbols = list(STOCK_UNIVERSE.keys())

    # Try Yahoo Finance first (free, real NSE data); fall back to synthetic
    try:
        from data_feed import YahooDataFeed

        feed = YahooDataFeed()
        data = {}
        for symbol in symbols:
            df = feed.get_historical(
                symbol,
                BACKTEST_START_DATE,
                BACKTEST_END_DATE,
                interval="1d",
            )
            if not df.empty:
                data[symbol] = df
        if not data:
            raise RuntimeError("No Yahoo data retrieved")
        logger.info("Using Yahoo Finance data for backtest (%d symbols).", len(data))
    except Exception:
        logger.warning(
            "Could not fetch Yahoo data — using synthetic data for backtest."
        )
        data = load_dummy_data(symbols, BACKTEST_START_DATE, BACKTEST_END_DATE)

    bt = Backtest(data)
    bt.run()


if __name__ == "__main__":
    main()
