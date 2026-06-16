**Project: Fully Automated Mean Reversion Trading Bot — Zerodha Kite**

Build a production-ready, fully automated stock trading bot in Python using the Zerodha Kite Connect API. The bot should implement a mean reversion strategy on Nifty 50 equities with a capital of under ₹1 lakh.
---
**Strategy:**
- Universe: Top 20–30 liquid Nifty 50 stocks
- Signal: RSI-based mean reversion — Buy when RSI < 35 (oversold), Sell/Exit when RSI > 65 (overbought)
- Confirmation filter: Price must be below 20-day SMA to buy, above 20-day SMA to sell
- Dual mode:
  - Intraday — square off all positions by 3:15 PM
  - Swing — hold with a 4% trailing stop-loss
- Position sizing: ₹5,000–₹10,000 per trade, max 10 open positions
- Risk per trade: Max 1.5% of total capital (~₹1,500 stop-loss)
---
**Architecture:**
Build the following modules as separate Python files:
1. `config.py` — API keys, stock universe, strategy parameters, mode toggle (intraday/swing)
2. `kite_client.py` — Kite Connect authentication, session management, token refresh
3. `data_feed.py` — Fetch OHLCV historical and live quote data using Kite API
4. `indicators.py` — Calculate RSI, SMA using `pandas-ta`; return signal (BUY / SELL / HOLD)
5. `strategy.py` — Core logic: scan universe, apply filters, generate trade signals
6. `order_manager.py` — Place, modify, cancel orders; handle MIS (intraday) and CNC (delivery) product types
7. `risk_manager.py` — Position sizing, max drawdown guard, daily loss limit cutoff
8. `portfolio_tracker.py` — Track open positions, P&L, trailing stop updates
9. `scheduler.py` — Run strategy scans every 5 minutes during market hours (9:20 AM – 3:15 PM IST) using APScheduler
10. `logger.py` — Log all signals, orders, and errors to file + SQLite
11. `notifier.py` — Send Telegram alerts for every order placed, SL hit, or error
12. `main.py` — Entry point that wires everything together
---
**Additional requirements:**
- Handle Kite API rate limits gracefully (exponential backoff on 429 errors)
- Auto square-off logic at 3:15 PM for intraday mode
- Daily loss limit: if total P&L drops below -₹3,000, halt all trading for the day
- Persist state to SQLite so the bot can recover from restarts without duplicate orders
- All credentials loaded from a `.env` file, never hardcoded
- Clean error handling throughout — no silent failures
---
**Deliverables:**
- All 12 Python files, fully implemented and ready to run
- `requirements.txt`
- `.env.example` with all required keys
- `README.md` with setup instructions, how to get Kite API credentials, and how to toggle intraday vs swing mode
- A separate `backtest.py` using `pandas` to validate the strategy on 6 months of historical data before going live
---
Start by building `config.py`, `kite_client.py`, and `data_feed.py` first, then proceed module by module. Ask me before making any assumptions about broker-specific behavior.