import signal
import sys
import time
import logging

import pandas as pd

import config
from indicators import SIGNAL_BUY, SIGNAL_SELL, SIGNAL_HOLD, Indicators
from strategy import Strategy
from risk_manager import RiskManager
from portfolio_tracker import PortfolioTracker
from scheduler import TradingScheduler
from logger import setup_logger, TradeLogger
from notifier import Notifier

if config.DATA_SOURCE == "kite":
    from kite_client import KiteClient
    from data_feed import DataFeed
    from order_manager import OrderManager
else:
    from data_feed import YahooDataFeed as DataFeed
    KiteClient = None
    OrderManager = None

logger: logging.Logger | None = None


class TradingBot:
    """Orchestrates all modules and runs the automated trading loop.

    Supports two data sources:
    - DATA_SOURCE=kite:  Full live trading via Kite Connect (paid plan)
    - DATA_SOURCE=yahoo: Free daily-candle paper trading via yfinance
    """

    def __init__(self):
        self.paper_trading = config.DATA_SOURCE != "kite"

        if self.paper_trading:
            logger.info("Running in PAPER-TRADING mode (data source: yahoo).")
            self.data_feed = DataFeed()
            self.order_manager = None
        else:
            self.kite_client = KiteClient()
            self.data_feed = DataFeed(self.kite_client)
            self.order_manager = OrderManager(self.kite_client)

        self.risk_manager = RiskManager()
        self.portfolio = PortfolioTracker()
        self.strategy = Strategy(self.data_feed)
        self.notifier = Notifier()
        self.trade_logger = TradeLogger()
        self.scheduler: TradingScheduler | None = None
        self._shutdown_requested = False

    def start(self):
        logger.info("=" * 50)
        logger.info(
            "Starting Mean Reversion Trading Bot — Mode: %s | Source: %s",
            config.TRADING_MODE.upper(),
            config.DATA_SOURCE.upper(),
        )
        logger.info("Capital: ₹%.0f | Max Positions: %d", config.TOTAL_CAPITAL, config.MAX_POSITIONS)
        logger.info("=" * 50)

        if not self.paper_trading:
            self.kite_client.connect()
            try:
                margins = self.kite_client.margins()
                logger.info("Kite API connected. Available margin: ₹%.2f", margins.get("net", 0))
            except Exception:
                logger.exception("Failed to fetch margins — check API credentials.")
                sys.exit(1)

        # Restore persisted positions
        self.portfolio.load_state()

        # Reset daily risk state (fresh start)
        self.risk_manager.reset_daily()

        # Notify startup
        mode_tag = " (PAPER)" if self.paper_trading else ""
        self.notifier.send(
            f"🤖 <b>Bot Started{mode_tag}</b>\n"
            f"Mode: {config.TRADING_MODE.upper()}\n"
            f"Data: {config.DATA_SOURCE.upper()}\n"
            f"Capital: ₹{config.TOTAL_CAPITAL:,.0f}\n"
            f"Open Positions: {self.portfolio.get_open_count()}"
        )

        # Start scheduler
        self.scheduler = TradingScheduler(
            scan_callback=self.run_scan,
            squareoff_callback=self.square_off_all,
        )
        self.scheduler.start()

        # Run one scan immediately on startup
        logger.info("Running initial scan...")
        self.run_scan()

        # Keep main thread alive
        signal.signal(signal.SIGINT, self._handle_shutdown)
        signal.signal(signal.SIGTERM, self._handle_shutdown)

        try:
            while not self._shutdown_requested:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
        finally:
            self.shutdown()

    def run_scan(self):
        """Core trading loop: scan → filter → execute → track."""
        if self.risk_manager.halted:
            logger.debug("Trading halted — scan skipped.")
            return

        # Update current prices for open positions
        open_symbols = self.portfolio.get_open_symbols()
        if open_symbols and not self.paper_trading:
            try:
                prices = self.data_feed.get_batch_ltp()
                self.portfolio.update_prices(prices)
            except Exception:
                logger.exception("Price update failed during scan.")

        # Check exit conditions for swing mode
        if config.TRADING_MODE == "swing":
            self._check_swing_exits()

        # Run strategy scan for new signals
        try:
            signals = self.strategy.scan()
        except Exception:
            logger.exception("Strategy scan failed.")
            return

        for sig in signals:
            if self.risk_manager.halted:
                logger.info("Daily loss limit hit — ignoring remaining signals.")
                break

            # Skip if already in a position for this symbol
            if self.portfolio.is_symbol_open(sig.symbol):
                logger.debug("Already in position: %s — skipping %s signal.", sig.symbol, sig.action)
                continue

            self.trade_logger.log_signal(sig.symbol, sig.action, sig.price)

            if sig.action == SIGNAL_BUY:
                self._execute_buy(sig)
            elif sig.action == SIGNAL_SELL:
                # SELL signal on a symbol we don't hold — ignore
                logger.debug("SELL signal for %s but no open position — ignored.", sig.symbol)

        # Update risk manager with total P&L
        try:
            total_pnl = self.portfolio.get_total_pnl()
            self.risk_manager.update_pnl(0)
            self.risk_manager._daily_pnl = self.portfolio.closed_pnl
            self.risk_manager.check_daily_loss_limit()
        except Exception:
            logger.exception("P&L update failed.")

    def _execute_buy(self, signal):
        """Place a BUY order (or paper-record it) with position sizing and risk checks."""
        if not self.risk_manager.can_trade(self.portfolio.get_open_count()):
            logger.info("Cannot trade — risk limits. Skipping %s BUY.", signal.symbol)
            return

        price = signal.price
        quantity = self._compute_quantity(price)
        stop_loss = self.risk_manager.compute_stop_loss_price(price, "BUY")

        if self.paper_trading:
            self._paper_buy(signal.symbol, price, quantity, stop_loss)
            return

        order_id = self.order_manager.place_entry(
            symbol=signal.symbol,
            action="BUY",
            price=price,
        )

        if order_id:
            self.portfolio.add_position(
                symbol=signal.symbol,
                quantity=quantity,
                entry_price=price,
                stop_loss=stop_loss,
                order_id=order_id,
            )
            self.trade_logger.log_order(
                signal.symbol, "BUY", quantity, price, order_id
            )
            self.notifier.order_placed(
                signal.symbol, "BUY", quantity, price, order_id
            )

            # Place initial stop-loss
            sl_order_id = self.order_manager.place_stop_loss(
                signal.symbol, quantity, stop_loss
            )
            if sl_order_id:
                self.portfolio.update_stop_loss(
                    signal.symbol, stop_loss, sl_order_id
                )

    def _paper_buy(self, symbol: str, price: float, quantity: int, stop_loss: float):
        """Record a paper BUY (no real order)."""
        self.portfolio.add_position(
            symbol=symbol,
            quantity=quantity,
            entry_price=price,
            stop_loss=stop_loss,
            order_id=None,
        )
        self.trade_logger.log_order(symbol, "BUY", quantity, price, None)
        self.notifier.order_placed(symbol, "BUY", quantity, price, None)
        logger.info(
            "[PAPER] BUY %s %d qty @ %.2f  stop=%.2f",
            symbol, quantity, price, stop_loss,
        )

    def _compute_quantity(self, price: float) -> int:
        """Compute share quantity for a trade."""
        import math
        trade_value = config.MAX_TRADE_VALUE
        return max(1, int(math.floor(trade_value / price)))

    def _execute_sell(self, symbol: str, quantity: int, price: float, reason: str = ""):
        """Exit a position with a market SELL order (or paper-record it)."""
        if self.paper_trading:
            self._paper_sell(symbol, quantity, price, reason)
            return

        order_id = self.order_manager.place_exit(symbol, quantity, price)
        if order_id:
            pnl = (price - self.portfolio.positions[symbol].entry_price) * quantity if symbol in self.portfolio.positions else 0
            self.trade_logger.log_exit(symbol, quantity, price, pnl)
            self.notifier.order_exit(symbol, quantity, price, pnl)

            pos = self.portfolio.positions.get(symbol)
            if pos and pos.sl_order_id:
                self.order_manager.cancel_order(pos.sl_order_id)

            self.portfolio.remove_position(symbol, price)
            self.risk_manager.update_pnl(pnl)

            if reason:
                self.notifier.send(f"Exit {symbol}: {reason}")
        else:
            logger.error("Failed to exit %s — will retry on next scan.", symbol)

    def _paper_sell(self, symbol: str, quantity: int, price: float, reason: str = ""):
        """Record a paper SELL (no real order)."""
        pnl = 0
        if symbol in self.portfolio.positions:
            pnl = (price - self.portfolio.positions[symbol].entry_price) * quantity
        self.trade_logger.log_exit(symbol, quantity, price, pnl)
        self.notifier.order_exit(symbol, quantity, price, pnl)
        self.portfolio.remove_position(symbol, price)
        self.risk_manager.update_pnl(pnl)
        logger.info(
            "[PAPER] SELL %s %d qty @ %.2f  pnl=%.2f  reason=%s",
            symbol, quantity, price, pnl, reason,
        )
        if reason:
            self.notifier.send(f"[PAPER] Exit {symbol}: {reason}")

    def _check_swing_exits(self):
        """For swing mode: check trailing stops and RSI exit conditions."""
        for pos in self.portfolio.get_all_positions():
            if config.TRADING_MODE != "swing":
                break
            df = self.data_feed.get_historical_for_strategy(pos.symbol)
            if df.empty:
                continue

            highest = Indicators.highest_since_entry(df, -len(df))
            new_stop = Indicators.trailing_stop_price(pos.entry_price, highest)
            if new_stop > pos.stop_loss:
                self.portfolio.update_stop_loss(pos.symbol, new_stop)
                if not self.paper_trading and pos.sl_order_id:
                    self.order_manager.modify_stop_loss(
                        pos.sl_order_id, new_stop, pos.quantity
                    )
                logger.info(
                    "%s trailing stop raised to %.2f", pos.symbol, new_stop
                )

            close = df["close"].iloc[-1]
            rsi = Indicators.rsi(df).iloc[-1]
            if pos.current_price <= new_stop:
                self._execute_sell(
                    pos.symbol, pos.quantity, close,
                    reason=f"Trailing stop triggered at {new_stop:.2f}"
                )
            elif not pd.isna(rsi) and rsi < 50:
                self._execute_sell(
                    pos.symbol, pos.quantity, close,
                    reason=f"RSI crossed below 50 ({rsi:.2f})"
                )

    def square_off_all(self):
        """Auto square-off: exit all open positions (intraday mode)."""
        logger.info("AUTO SQUARE-OFF: Closing all positions.")
        positions = list(self.portfolio.positions.values())
        for pos in positions:
            self._execute_sell(
                pos.symbol, pos.quantity, pos.current_price or pos.entry_price,
                reason="Auto square-off"
            )
        self.notifier.send("📊 <b>Auto Square-Off Complete</b>")
        total_pnl = self.portfolio.closed_pnl
        trades = self.portfolio.get_open_count()
        self.notifier.daily_summary(total_pnl, trades)

    def _handle_shutdown(self, signum, frame):
        logger.info("Shutdown signal received (%s).", signum)
        self._shutdown_requested = True

    def shutdown(self):
        logger.info("Shutting down...")
        if self.scheduler:
            self.scheduler.stop()
        if not self.paper_trading and hasattr(self, "kite_client"):
            self.kite_client.disconnect_ticker()
        logger.info("Bot stopped.")


def main():
    global logger
    setup_logger()
    logger = logging.getLogger(__name__)
    bot = TradingBot()
    bot.start()


if __name__ == "__main__":
    main()
