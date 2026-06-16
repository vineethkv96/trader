import logging
import sqlite3
from datetime import datetime
from dataclasses import dataclass, field

import config

logger = logging.getLogger(__name__)


@dataclass
class Position:
    symbol: str
    quantity: int
    entry_price: float
    current_price: float = 0.0
    stop_loss: float = 0.0
    highest_high: float = 0.0
    order_id: int | None = None
    sl_order_id: int | None = None
    entry_time: str = ""
    product: str = ""

    @property
    def pnl(self) -> float:
        if self.current_price == 0:
            return 0.0
        return (self.current_price - self.entry_price) * self.quantity

    @property
    def pnl_pct(self) -> float:
        if self.entry_price == 0:
            return 0.0
        return ((self.current_price / self.entry_price) - 1) * 100


class PortfolioTracker:
    """Track open positions, P&L, and persist state to SQLite."""

    def __init__(self):
        self.positions: dict[str, Position] = {}
        self.closed_pnl: float = 0.0
        self._init_db()

    # ── Database ───────────────────────────────────────────────────────

    def _init_db(self):
        with sqlite3.connect(config.DB_PATH) as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS positions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    symbol TEXT NOT NULL,
                    quantity INTEGER NOT NULL,
                    entry_price REAL NOT NULL,
                    stop_loss REAL DEFAULT 0,
                    order_id INTEGER,
                    sl_order_id INTEGER,
                    entry_time TEXT,
                    exit_time TEXT,
                    exit_price REAL,
                    pnl REAL DEFAULT 0,
                    status TEXT DEFAULT 'OPEN',
                    product TEXT,
                    UNIQUE(symbol, status)
                )
            """)
            conn.execute("""
                CREATE TABLE IF NOT EXISTS trade_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    action TEXT NOT NULL,
                    quantity INTEGER,
                    price REAL,
                    order_id INTEGER,
                    message TEXT
                )
            """)
            conn.commit()

    def _save_position(self, pos: Position):
        with sqlite3.connect(config.DB_PATH) as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO positions
                    (symbol, quantity, entry_price, stop_loss, order_id,
                     sl_order_id, entry_time, status, product)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'OPEN', ?)
                """,
                (
                    pos.symbol,
                    pos.quantity,
                    pos.entry_price,
                    pos.stop_loss,
                    pos.order_id,
                    pos.sl_order_id,
                    pos.entry_time,
                    pos.product,
                ),
            )
            conn.commit()

    def _close_position_in_db(self, symbol: str, exit_price: float, pnl: float):
        with sqlite3.connect(config.DB_PATH) as conn:
            conn.execute(
                """
                UPDATE positions
                SET status='CLOSED', exit_time=?, exit_price=?, pnl=?
                WHERE symbol=? AND status='OPEN'
                """,
                (datetime.now().isoformat(), exit_price, pnl, symbol),
            )
            conn.commit()

    def load_state(self):
        """Restore open positions from SQLite after restart."""
        conn = sqlite3.connect(config.DB_PATH)
        conn.row_factory = sqlite3.Row
        try:
            rows = conn.execute(
                "SELECT * FROM positions WHERE status='OPEN'"
            ).fetchall()
            for row in rows:
                self.positions[row["symbol"]] = Position(
                    symbol=row["symbol"],
                    quantity=row["quantity"],
                    entry_price=row["entry_price"],
                    stop_loss=row["stop_loss"],
                    order_id=row["order_id"],
                    sl_order_id=row["sl_order_id"],
                    entry_time=row["entry_time"],
                    product=row["product"] or config.get_product(),
                    highest_high=row["entry_price"],
                )
            logger.info("Loaded %d open positions from DB.", len(self.positions))
        finally:
            conn.close()

    # ── Position Management ───────────────────────────────────────────

    def add_position(
        self,
        symbol: str,
        quantity: int,
        entry_price: float,
        stop_loss: float = 0.0,
        order_id: int | None = None,
    ):
        if symbol in self.positions:
            logger.warning("Position already exists for %s — skipping add.", symbol)
            return
        pos = Position(
            symbol=symbol,
            quantity=quantity,
            entry_price=entry_price,
            stop_loss=stop_loss,
            highest_high=entry_price,
            order_id=order_id,
            entry_time=datetime.now().isoformat(),
            product=config.get_product(),
        )
        self.positions[symbol] = pos
        self._save_position(pos)
        logger.info(
            "Position opened: %s %dqty @ %.2f  SL=%.2f",
            symbol,
            quantity,
            entry_price,
            stop_loss,
        )

    def remove_position(self, symbol: str, exit_price: float):
        if symbol not in self.positions:
            logger.warning("No open position for %s — cannot remove.", symbol)
            return
        pos = self.positions.pop(symbol)
        pnl = (exit_price - pos.entry_price) * pos.quantity
        self.closed_pnl += pnl
        self._close_position_in_db(symbol, exit_price, pnl)
        logger.info(
            "Position closed: %s exit=%.2f P&L=%.2f total_closed_P&L=%.2f",
            symbol,
            exit_price,
            pnl,
            self.closed_pnl,
        )

    def update_prices(self, prices: dict[str, float]):
        """Bulk-update current prices and recompute highest_high."""
        for symbol, price in prices.items():
            if symbol in self.positions:
                self.positions[symbol].current_price = price
                if price > self.positions[symbol].highest_high:
                    self.positions[symbol].highest_high = price

    def update_stop_loss(self, symbol: str, new_sl: float, sl_order_id: int | None = None):
        if symbol in self.positions:
            self.positions[symbol].stop_loss = new_sl
            if sl_order_id:
                self.positions[symbol].sl_order_id = sl_order_id
            with sqlite3.connect(config.DB_PATH) as conn:
                conn.execute(
                    "UPDATE positions SET stop_loss=?, sl_order_id=? "
                    "WHERE symbol=? AND status='OPEN'",
                    (new_sl, sl_order_id, symbol),
                )
                conn.commit()

    def get_open_symbols(self) -> list[str]:
        return list(self.positions.keys())

    def get_open_count(self) -> int:
        return len(self.positions)

    def get_total_pnl(self, prices: dict[str, float] | None = None) -> float:
        if prices:
            self.update_prices(prices)
        unrealised = sum(p.pnl for p in self.positions.values())
        return self.closed_pnl + unrealised

    def is_symbol_open(self, symbol: str) -> bool:
        return symbol in self.positions

    def get_all_positions(self) -> list[Position]:
        return list(self.positions.values())
