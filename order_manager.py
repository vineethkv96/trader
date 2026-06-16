import logging
import math
from datetime import datetime

import config
from kite_client import KiteClient

logger = logging.getLogger(__name__)

ORDER_TYPE_MARKET = "MARKET"
ORDER_TYPE_LIMIT = "LIMIT"
ORDER_TYPE_SL = "SL"
ORDER_TYPE_SLM = "SL-M"

TRANSACTION_BUY = "BUY"
TRANSACTION_SELL = "SELL"


class OrderManager:
    """Place, modify, cancel orders via Kite Connect."""

    def __init__(self, kite_client: KiteClient):
        self.kite = kite_client

    @property
    def product(self) -> str:
        return config.get_product()

    def _tradingsymbol(self, symbol: str) -> str:
        return symbol  # Kite uses plain symbol for NSE equities

    # ── Quantity Calculation ──────────────────────────────────────────

    def compute_quantity(
        self, price: float, trade_value: float | None = None
    ) -> int:
        """Calculate the number of shares to trade given a price and target
        trade value. Quantity is rounded down to the nearest integer."""
        if trade_value is None:
            trade_value = config.MAX_TRADE_VALUE
        qty = trade_value / price
        return max(1, int(math.floor(qty)))

    # ── Entry Orders ───────────────────────────────────────────────────

    def place_entry(
        self,
        symbol: str,
        action: str,
        price: float,
        trade_value: float | None = None,
    ) -> int | None:
        """Place a market entry order.

        Returns the Kite order_id on success, None on failure.
        """
        qty = self.compute_quantity(price, trade_value)
        exchange = config.EXCHANGE
        tradingsymbol = self._tradingsymbol(symbol)

        try:
            order_id = self.kite.place_order(
                variety=self.kite.get_kite().VARIETY_REGULAR,
                exchange=exchange,
                tradingsymbol=tradingsymbol,
                transaction_type=action,
                quantity=qty,
                product=self.product,
                order_type=ORDER_TYPE_MARKET,
            )
            logger.info(
                "Entry: %s %s %d qty @ ~%.2f  order_id=%s",
                action,
                symbol,
                qty,
                price,
                order_id,
            )
            return order_id
        except Exception:
            logger.exception("Entry order failed for %s (%s)", symbol, action)
            return None

    # ── Exit / Square-off ──────────────────────────────────────────────

    def place_exit(
        self, symbol: str, quantity: int, price: float = 0
    ) -> int | None:
        """Place a market SELL order to exit an existing position."""
        exchange = config.EXCHANGE
        tradingsymbol = self._tradingsymbol(symbol)

        try:
            order_id = self.kite.place_order(
                variety=self.kite.get_kite().VARIETY_REGULAR,
                exchange=exchange,
                tradingsymbol=tradingsymbol,
                transaction_type=TRANSACTION_SELL,
                quantity=quantity,
                product=self.product,
                order_type=ORDER_TYPE_MARKET,
            )
            logger.info(
                "Exit: SELL %s %d qty order_id=%s",
                symbol,
                quantity,
                order_id,
            )
            return order_id
        except Exception:
            logger.exception("Exit order failed for %s", symbol)
            return None

    def square_off_all(self, positions: list[dict]) -> list[int]:
        """Close every open position. Used for intraday auto square-off."""
        order_ids = []
        for pos in positions:
            symbol = pos.get("tradingsymbol", "")
            qty = pos.get("quantity", 0)
            if qty > 0:
                oid = self.place_exit(symbol, qty)
                if oid:
                    order_ids.append(oid)
        return order_ids

    # ── Stop-Loss Orders ───────────────────────────────────────────────

    def place_stop_loss(
        self,
        symbol: str,
        quantity: int,
        trigger_price: float,
    ) -> int | None:
        """Place an SL-M order (stop-loss market)."""
        exchange = config.EXCHANGE
        tradingsymbol = self._tradingsymbol(symbol)
        price = round(trigger_price * 0.99, 2)

        try:
            order_id = self.kite.place_order(
                variety=self.kite.get_kite().VARIETY_REGULAR,
                exchange=exchange,
                tradingsymbol=tradingsymbol,
                transaction_type=TRANSACTION_SELL,
                quantity=quantity,
                product=self.product,
                order_type=ORDER_TYPE_SLM,
                price=price,
                trigger_price=trigger_price,
            )
            logger.info(
                "SL-M placed: %s %dqty trigger=%.2f order_id=%s",
                symbol,
                quantity,
                trigger_price,
                order_id,
            )
            return order_id
        except Exception:
            logger.exception("SL-M order failed for %s", symbol)
            return None

    # ── Modify & Cancel ────────────────────────────────────────────────

    def modify_stop_loss(
        self,
        order_id: int,
        new_trigger: float,
        quantity: int,
    ) -> bool:
        """Modify an existing stop-loss order's trigger price."""
        try:
            self.kite.modify_order(
                order_id=order_id,
                trigger_price=new_trigger,
                order_type=ORDER_TYPE_SLM,
                price=round(new_trigger * 0.99, 2),
            )
            logger.info(
                "SL modified: order_id=%s new_trigger=%.2f",
                order_id,
                new_trigger,
            )
            return True
        except Exception:
            logger.exception("SL modify failed for order_id=%s", order_id)
            return False

    def cancel_order(self, order_id: int) -> bool:
        """Cancel a pending order."""
        try:
            self.kite.cancel_order(order_id=order_id)
            logger.info("Order cancelled: %s", order_id)
            return True
        except Exception:
            logger.exception("Cancel failed for order_id=%s", order_id)
            return False

    # ── Order Book ─────────────────────────────────────────────────────

    def get_pending_orders(self) -> list[dict]:
        """Return all open/pending orders."""
        try:
            all_orders = self.kite.orders()
            return [o for o in all_orders if o.get("status") in ("OPEN", "TRIGGER PENDING", "PENDING")]
        except Exception:
            logger.exception("Failed to fetch orders")
            return []

    def get_completed_orders(self) -> list[dict]:
        """Return today's completed orders."""
        try:
            all_orders = self.kite.orders()
            return [o for o in all_orders if o.get("status") == "COMPLETE"]
        except Exception:
            logger.exception("Failed to fetch orders")
            return []
