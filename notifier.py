import logging
from urllib.parse import urlencode
from urllib.request import Request, urlopen
from urllib.error import URLError

import config

logger = logging.getLogger(__name__)

TELEGRAM_API = "https://api.telegram.org"


class Notifier:
    """Send alerts via Telegram Bot API."""

    def __init__(self):
        self.bot_token = config.TELEGRAM_BOT_TOKEN
        self.chat_id = config.TELEGRAM_CHAT_ID
        self._enabled = bool(self.bot_token and self.chat_id)
        if not self._enabled:
            logger.info("Telegram notifications disabled (no token/chat_id).")

    def send(self, message: str):
        if not self._enabled:
            return
        url = f"{TELEGRAM_API}/bot{self.bot_token}/sendMessage"
        data = urlencode({
            "chat_id": self.chat_id,
            "text": message,
            "parse_mode": "HTML",
        }).encode()
        req = Request(url, data=data, method="POST")
        try:
            with urlopen(req, timeout=3):
                pass
        except URLError as e:
            logger.debug("Telegram send skipped: %s", e)

    def order_placed(
        self,
        symbol: str,
        action: str,
        quantity: int,
        price: float,
        order_id: int,
    ):
        msg = (
            f"<b>{action} ORDER PLACED</b>\n"
            f"Symbol: {symbol}\n"
            f"Qty: {quantity}\n"
            f"Price: ₹{price:.2f}\n"
            f"Order ID: {order_id}\n"
            f"Mode: {config.TRADING_MODE.upper()}"
        )
        self.send(msg)

    def order_exit(
        self,
        symbol: str,
        quantity: int,
        price: float,
        pnl: float,
    ):
        emoji = "🟢" if pnl >= 0 else "🔴"
        msg = (
            f"{emoji} <b>EXIT</b>\n"
            f"Symbol: {symbol}\n"
            f"Qty: {quantity}\n"
            f"Price: ₹{price:.2f}\n"
            f"P&L: ₹{pnl:+.2f}"
        )
        self.send(msg)

    def stop_loss_hit(self, symbol: str, price: float):
        msg = (
            f"🚨 <b>STOP-LOSS HIT</b>\n"
            f"Symbol: {symbol}\n"
            f"Trigger: ₹{price:.2f}"
        )
        self.send(msg)

    def error(self, context: str, error: str):
        msg = (
            f"⚠️ <b>ERROR</b>\n"
            f"Context: {context}\n"
            f"Details: {error}"
        )
        self.send(msg)

    def daily_summary(self, pnl: float, trades: int):
        emoji = "🟢" if pnl >= 0 else "🔴"
        msg = (
            f"{emoji} <b>DAILY SUMMARY</b>\n"
            f"Total P&L: ₹{pnl:+.2f}\n"
            f"Trades: {trades}"
        )
        self.send(msg)

    def halt_alert(self, reason: str):
        msg = (
            f"🛑 <b>TRADING HALTED</b>\n"
            f"Reason: {reason}"
        )
        self.send(msg)
