# Mean Reversion Trading Bot — Zerodha Kite Connect

A fully automated stock trading bot implementing an RSI-based mean reversion
strategy on Nifty 50 equities. Supports **intraday** (MIS) and **swing** (CNC)
trading with built-in risk management, Telegram alerts, and SQLite persistence.

---

## Strategy

| Parameter        | Value                              |
|------------------|------------------------------------|
| Universe         | Top 25 liquid Nifty 50 stocks      |
| Entry Signal     | RSI(14) < **35** AND Close < SMA(20) |
| Exit Signal      | RSI(14) > **65** AND Close > SMA(20) |
| Intraday Exit    | Auto square-off at **3:15 PM IST** |
| Swing Exit       | 4% trailing stop-loss + RSI < 50   |
| Position Size    | ₹5,000 – ₹10,000 per trade          |
| Max Positions    | 10                                 |
| Max Risk/Trade   | 1.5% of capital (~₹1,500)          |
| Daily Loss Limit | Halt all trading if P&L ≤ –₹3,000  |

---

## Prerequisites

- Python **3.10+**
- A [Zerodha Kite Connect](https://kite.trade) developer account *(only for
  real order placement — see Data Source Options below)*
- `pip` (or `uv` / `poetry`)

### Data Source Options

The bot supports two data sources, controlled by `DATA_SOURCE` in `.env`:

| `DATA_SOURCE`  | Data              | Orders                | Kite Plan          | Cost         |
|----------------|-------------------|-----------------------|--------------------|--------------|
| `yahoo` (default) | Daily candles from yfinance | Paper (tracked in SQLite) | None required | **Free**     |
| `kite`         | Historical + live from Kite | Real (Kite Connect)   | Connect/API plan   | ~₹2,000/mo  |

**`yahoo` mode is recommended to start with.** You get a full year of NSE
daily candles for free, real RSI/SMA signals, swing-mode trailing stops,
and trade logging — just no real money moves. The free Kite Personal plan
does not include API access for historical data or live trading, so this
is the only path that works without a paid subscription. Switch to
`DATA_SOURCE=kite` later when you're ready to go live.

### 1. Install dependencies

```bash
pip install -r requirements.txt
```

### 2. Get Kite Connect API credentials *(only for `DATA_SOURCE=kite`)*

1. Sign up at [developers.kite.trade](https://developers.kite.trade)
2. Create a new app — you'll get an **API Key** and **API Secret**
3. Subscribe to the **Historical Data API** tier (required for historical
   candles; ~₹2,000/month). Without this, the API rejects all
   `historical_data` calls with `Insufficient permission for that call`.
4. Generate an **access token**:
   - Go to [kite.trade/connect/login](https://kite.trade/connect/login) / [new](https://kite.zerodha.com/connect/login?api_key=&v=3)
   - Login with your Zerodha credentials
   - Note the `request_token` from the URL
   - Run the helper script to exchange it for an access token:

```python
from kiteconnect import KiteConnect

kite = KiteConnect(api_key="YOUR_API_KEY")
session = kite.generate_session("REQUEST_TOKEN", "YOUR_API_SECRET")
print("ACCESS_TOKEN:", session["access_token"])
```

5. Optionally set up a **Telegram Bot** for alerts:
   - Chat with [@BotFather](https://t.me/BotFather) to create a bot
   - Get your `chat_id` by sending a message and calling
     `https://api.telegram.org/bot<TOKEN>/getUpdates`

### 3. Configure environment

```bash
cp .env.example .env
# Edit .env with your actual credentials
# For free paper trading, just set DATA_SOURCE=yahoo (the default)
```

### 4. Update instrument tokens *(only for `DATA_SOURCE=kite`)*

The tokens in `config.py` are **examples only** and may be stale. Zerodha
changes instrument tokens daily. To get current tokens:

```bash
curl https://api.kite.trade/instruments/NSE > instruments.csv
```

Then update the `STOCK_UNIVERSE` dict in `config.py` with the `instrument_token`
for each symbol from the CSV. (Not needed for `yahoo` mode — yfinance uses
symbol names directly.)

---

## Usage

### Toggle Trading Mode

In `.env`:

```env
# For intraday (MIS orders, auto square-off at 3:15 PM):
TRADING_MODE=intraday

# For swing (CNC deliveries, trailing stop-loss):
TRADING_MODE=swing
```

### Run the bot

```bash
python main.py
```

The bot will:
1. Connect to Kite and verify API access
2. Restore any open positions from SQLite
3. Start scanning every 5 minutes during market hours (9:20 AM – 3:15 PM)
4. Auto square-off at 3:15 PM if in intraday mode
5. Log everything to `trader.log` and `trader.db`

### Backtest before going live

```bash
python backtest.py
```

Validates the strategy on 6 months of historical data (Jan–Jun 2025 by default).
Configure the date range in `.env`.

---

## Architecture

```
trader/
├── main.py               # Entry point — wires everything together
├── config.py             # All parameters loaded from .env
├── kite_client.py        # Kite Connect wrapper with rate-limit backoff
├── data_feed.py          # OHLCV historical & live quote fetching
├── indicators.py         # RSI, SMA calculations + signal generation
├── strategy.py           # Universe scan, filter application
├── order_manager.py      # Order placement, modification, cancellation
├── risk_manager.py       # Position sizing, drawdown guard, loss limits
├── portfolio_tracker.py  # Position tracking, P&L, SQLite persistence
├── scheduler.py          # APScheduler-based cron during market hours
├── logger.py             # File + SQLite structured logging
├── notifier.py           # Telegram alerting
├── backtest.py           # Historical strategy validation
├── requirements.txt
├── .env.example
└── README.md
```

---

## Database

All trades and positions are persisted in `trader.db` (SQLite). If the bot
restarts mid-session, it recovers open positions and continues without
duplicate orders.

**Tables:**
- `positions` — Open & closed positions with entry/exit details
- `trade_log` — Every signal, order, exit, and error event

---

## Safety Features

- **Exponential backoff** on Kite API 429 rate-limit errors
- **Daily loss limit** — halts all trading if P&L ≤ –₹3,000
- **Max positions cap** — never exceeds 10 simultaneous positions
- **Per-trade stop-loss** — 1.5% risk cap enforced at order placement
- **Auto square-off** — all MIS positions closed by 3:15 PM
- **Persistence** — recovers state after unexpected restarts
- **No hardcoded secrets** — everything from `.env`

---

## Disclaimer

This bot places real orders with real money. **Use at your own risk.** Always
backtest first and run with paper/small capital until you're confident in the
strategy's performance. The author is not responsible for any financial losses.
