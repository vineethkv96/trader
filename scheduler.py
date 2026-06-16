import logging
from datetime import datetime, time
from zoneinfo import ZoneInfo

from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

import config

logger = logging.getLogger(__name__)

IST = ZoneInfo("Asia/Kolkata")


class TradingScheduler:
    """Schedule strategy scans and auto-square-off during market hours."""

    def __init__(self, scan_callback, squareoff_callback=None):
        self._scheduler = BackgroundScheduler(timezone=IST)
        self._scan_callback = scan_callback
        self._squareoff_callback = squareoff_callback or (lambda: None)

    def start(self):
        """Start the APScheduler with market-hours cron triggers.

        Strategy scan: every N minutes between 9:20 and 15:15 IST.
        Square-off: at 15:15 IST (intraday only).
        """
        interval = config.SCAN_INTERVAL_MINUTES

        self._scheduler.add_job(
            self._wrapped_scan,
            CronTrigger(
                day_of_week="mon-fri",
                hour="9-14",
                minute=f"*/{interval}",
                timezone=IST,
            ),
            id="strategy_scan",
            name="Strategy scan",
            misfire_grace_time=300,
        )

        # Cover the 15:00–15:15 window (hour=15, minutes 0-15)
        self._scheduler.add_job(
            self._wrapped_scan,
            CronTrigger(
                day_of_week="mon-fri",
                hour="15",
                minute="0,5,10",
                timezone=IST,
            ),
            id="strategy_scan_end",
            name="Strategy scan (final window)",
            misfire_grace_time=120,
        )

        if config.TRADING_MODE == "intraday" and self._squareoff_callback:
            self._scheduler.add_job(
                self._wrapped_squareoff,
                CronTrigger(
                    day_of_week="mon-fri",
                    hour=config.SQUARE_OFF_HOUR,
                    minute=config.SQUARE_OFF_MINUTE,
                    timezone=IST,
                ),
                id="auto_squareoff",
                name="Auto square-off",
                misfire_grace_time=60,
            )
            logger.info(
                "Auto square-off scheduled at %02d:%02d IST.",
                config.SQUARE_OFF_HOUR,
                config.SQUARE_OFF_MINUTE,
            )

        self._scheduler.start()
        logger.info(
            "Scheduler started. Scan every %d min during market hours.",
            interval,
        )

    def _wrapped_scan(self):
        """Call the scan callback inside market-hours guard."""
        if not self._is_market_open():
            logger.debug("Outside market hours — skipping scan.")
            return
        try:
            self._scan_callback()
        except Exception:
            logger.exception("Scan callback raised an exception.")

    def _wrapped_squareoff(self):
        try:
            self._squareoff_callback()
        except Exception:
            logger.exception("Square-off callback raised an exception.")

    @staticmethod
    def _is_market_open() -> bool:
        now = datetime.now(IST)
        market_open = time(config.MARKET_OPEN_HOUR, config.MARKET_OPEN_MINUTE)
        market_close = time(config.MARKET_CLOSE_HOUR, config.MARKET_CLOSE_MINUTE)
        return market_open <= now.time() < market_close

    def stop(self):
        """Shut down the scheduler cleanly."""
        self._scheduler.shutdown(wait=False)
        logger.info("Scheduler stopped.")
