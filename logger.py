import logging
import logging.handlers
import sqlite3
from datetime import datetime

import config


def setup_logger() -> logging.Logger:
    """Configure the root logger with file + console handlers.

    Also sets up a SQLite handler for structured event logging.
    """
    logger = logging.getLogger()
    logger.setLevel(logging.DEBUG)

    # Console handler — INFO and above
    console = logging.StreamHandler()
    console.setLevel(logging.INFO)
    console.setFormatter(
        logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
            datefmt="%H:%M:%S",
        )
    )

    # Rotating file handler — DEBUG and above, 5 MB × 3 backups
    file_handler = logging.handlers.RotatingFileHandler(
        config.LOG_FILE, maxBytes=5 * 1024 * 1024, backupCount=3
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(
        logging.Formatter(
            "%(asctime)s [%(levelname)s] %(name)s (%(filename)s:%(lineno)d): "
            "%(message)s"
        )
    )

    logger.addHandler(console)
    logger.addHandler(file_handler)

    # Suppress noisy third-party loggers
    logging.getLogger("urllib3").setLevel(logging.WARNING)
    logging.getLogger("apscheduler").setLevel(logging.WARNING)
    logging.getLogger("kiteconnect").setLevel(logging.WARNING)

    return logger


class TradeLogger:
    """Persist trading events to SQLite for audit / recovery."""

    TABLE = "trade_log"

    def __init__(self):
        self._init_db()

    def _init_db(self):
        with sqlite3.connect(config.DB_PATH) as conn:
            conn.execute(f"""
                CREATE TABLE IF NOT EXISTS {self.TABLE} (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    symbol TEXT,
                    action TEXT NOT NULL,
                    quantity INTEGER,
                    price REAL,
                    order_id INTEGER,
                    message TEXT
                )
            """)
            conn.commit()

    def log(self, **kwargs):
        kwargs.setdefault("timestamp", datetime.now().isoformat())
        with sqlite3.connect(config.DB_PATH) as conn:
            conn.execute(
                f"INSERT INTO {self.TABLE} "
                "(timestamp, symbol, action, quantity, price, order_id, message) "
                "VALUES (:timestamp, :symbol, :action, :quantity, :price, "
                ":order_id, :message)",
                kwargs,
            )
            conn.commit()

    def log_signal(self, symbol: str, action: str, price: float):
        logging.getLogger("strategy").info("Signal: %s %s @ %.2f", action, symbol, price)
        self.log(symbol=symbol, action=f"SIGNAL_{action}", price=price, message="Signal generated")

    def log_order(self, symbol: str, action: str, qty: int, price: float, order_id: int):
        logging.getLogger("orders").info("Order: %s %s %dqty @ %.2f id=%s", action, symbol, qty, price, order_id)
        self.log(symbol=symbol, action=f"ORDER_{action}", quantity=qty, price=price, order_id=order_id, message="Order placed")

    def log_exit(self, symbol: str, qty: int, price: float, pnl: float):
        logging.getLogger("portfolio").info("Exit: %s %dqty @ %.2f P&L=%.2f", symbol, qty, price, pnl)
        self.log(symbol=symbol, action="EXIT", quantity=qty, price=price, message=f"P&L={pnl:.2f}")

    def log_error(self, context: str, error: str):
        logging.getLogger("errors").error("%s: %s", context, error)
        self.log(action="ERROR", message=f"{context}: {error}")

    def log_halt(self, reason: str):
        logging.getLogger("risk").critical("HALT: %s", reason)
        self.log(action="HALT", message=reason)
