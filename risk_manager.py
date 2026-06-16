import logging
from dataclasses import dataclass, field

import config

logger = logging.getLogger(__name__)


@dataclass
class RiskManager:
    """Enforce position sizing, max drawdown, and daily loss limits."""

    total_capital: float = config.TOTAL_CAPITAL
    daily_loss_limit: float = config.DAILY_LOSS_LIMIT
    max_risk_per_trade: float = config.MAX_RISK_PER_TRADE
    max_positions: int = config.MAX_POSITIONS

    _daily_pnl: float = field(default=0.0, init=False)
    _halted: bool = field(default=False, init=False)

    # ── Daily P&L Tracking ────────────────────────────────────────────

    def update_pnl(self, pnl: float):
        """Add a realised P&L amount to the daily total."""
        self._daily_pnl += pnl
        logger.debug(
            "Daily P&L updated: %.2f (total: %.2f)", pnl, self._daily_pnl
        )

    @property
    def daily_pnl(self) -> float:
        return self._daily_pnl

    @property
    def halted(self) -> bool:
        return self._halted

    def reset_daily(self):
        """Reset the daily P&L and halt flag — called at market open."""
        self._daily_pnl = 0.0
        self._halted = False
        logger.info("Daily risk state reset.")

    # ── Loss-Limit Check ──────────────────────────────────────────────

    def check_daily_loss_limit(self) -> bool:
        """Return True if trading is still allowed; halt if limit breached."""
        if self._daily_pnl <= self.daily_loss_limit:
            self._halted = True
            logger.critical(
                "DAILY LOSS LIMIT BREACHED: P&L=%.2f / limit=%.2f — "
                "halting all trading for the day.",
                self._daily_pnl,
                self.daily_loss_limit,
            )
            return False
        return True

    # ── Pre-Trade Checks ──────────────────────────────────────────────

    def can_trade(self, open_positions: int) -> bool:
        """Check if a new trade can be opened."""
        if self._halted:
            logger.warning("Trading halted — daily loss limit hit.")
            return False
        if open_positions >= self.max_positions:
            logger.warning(
                "Max positions reached: %d/%d", open_positions, self.max_positions
            )
            return False
        if not self.check_daily_loss_limit():
            return False
        return True

    def compute_position_size(self, price: float) -> int:
        """Return the number of shares that respects max trade value.

        Value ∈ [MIN_TRADE_VALUE, MAX_TRADE_VALUE].
        """
        max_qty = int(config.MAX_TRADE_VALUE / price)
        min_qty = max(1, int(config.MIN_TRADE_VALUE / price))
        return max(min_qty, min(max_qty, max_qty))

    def compute_stop_loss_price(
        self, entry_price: float, action: str
    ) -> float:
        """Calculate the absolute stop-loss price so that max loss per
        trade ≤ MAX_RISK_PER_TRADE % of total capital."""
        risk_amount = self.total_capital * self.max_risk_per_trade
        # Approximate — sl distance as % of entry
        sl_pct = risk_amount / (entry_price * self.compute_position_size(entry_price))

        if action == "BUY":
            return entry_price * (1 - max(sl_pct, 0.01))
        else:
            return entry_price * (1 + max(sl_pct, 0.01))
