import os
from dotenv import load_dotenv

load_dotenv(override=True)

# ── Kite Connect API Credentials ──────────────────────────────────────────
API_KEY = os.getenv("KITE_API_KEY", "").strip()
API_SECRET = os.getenv("KITE_API_SECRET", "").strip()
ACCESS_TOKEN = os.getenv("KITE_ACCESS_TOKEN", "").strip()

# ── Trading Mode ──────────────────────────────────────────────────────────
# "intraday" or "swing"
TRADING_MODE = os.getenv("TRADING_MODE", "intraday")

# ── Data Source ───────────────────────────────────────────────────────────
# "kite" (paid Kite Connect API) or "yahoo" (free, daily candles only).
# When "yahoo", the bot runs in paper-trading mode — no real orders placed.
DATA_SOURCE = os.getenv("DATA_SOURCE", "yahoo").lower()

# ── Capital & Risk ─────────────────────────────────────────────────────────
TOTAL_CAPITAL = float(os.getenv("TOTAL_CAPITAL", "100000"))
MAX_POSITIONS = int(os.getenv("MAX_POSITIONS", "10"))
MIN_TRADE_VALUE = float(os.getenv("MIN_TRADE_VALUE", "5000"))
MAX_TRADE_VALUE = float(os.getenv("MAX_TRADE_VALUE", "10000"))
MAX_RISK_PER_TRADE = float(os.getenv("MAX_RISK_PER_TRADE", "0.015"))  # 1.5%
DAILY_LOSS_LIMIT = float(os.getenv("DAILY_LOSS_LIMIT", "-3000"))

# ── Strategy Parameters ────────────────────────────────────────────────────
RSI_PERIOD = int(os.getenv("RSI_PERIOD", "14"))
RSI_OVERSOLD = int(os.getenv("RSI_OVERSOLD", "35"))
RSI_OVERBOUGHT = int(os.getenv("RSI_OVERBOUGHT", "65"))
SMA_PERIOD = int(os.getenv("SMA_PERIOD", "20"))
HISTORICAL_DAYS = int(os.getenv("HISTORICAL_DAYS", "30"))

# ── Swing Mode Parameters ─────────────────────────────────────────────────
TRAILING_STOP_PCT = float(os.getenv("TRAILING_STOP_PCT", "0.04"))  # 4%

# ── Intraday Auto Square-off ──────────────────────────────────────────────
SQUARE_OFF_HOUR = int(os.getenv("SQUARE_OFF_HOUR", "15"))
SQUARE_OFF_MINUTE = int(os.getenv("SQUARE_OFF_MINUTE", "15"))

# ── Market Hours ───────────────────────────────────────────────────────────
MARKET_OPEN_HOUR = int(os.getenv("MARKET_OPEN_HOUR", "9"))
MARKET_OPEN_MINUTE = int(os.getenv("MARKET_OPEN_MINUTE", "20"))
MARKET_CLOSE_HOUR = int(os.getenv("MARKET_CLOSE_HOUR", "15"))
MARKET_CLOSE_MINUTE = int(os.getenv("MARKET_CLOSE_MINUTE", "30"))

# ── Scheduling ─────────────────────────────────────────────────────────────
SCAN_INTERVAL_MINUTES = int(os.getenv("SCAN_INTERVAL_MINUTES", "5"))

# ── Stock Universe ─────────────────────────────────────────────────────────
# Top 25 liquid Nifty 50 stocks with their Kite instrument tokens.
# Tokens can be obtained via kite.ltp(["NSE:NIFTY 50"]) or from the Kite
# instruments dump. Update these before running.
STOCK_UNIVERSE = {
    "RELIANCE":     {"token": 738561,    "name": "Reliance Industries"},
    "TCS":          {"token": 2953217,   "name": "Tata Consultancy Services"},
    "HDFCBANK":     {"token": 341249,    "name": "HDFC Bank"},
    "INFY":         {"token": 408065,    "name": "Infosys"},
    "ICICIBANK":    {"token": 1270529,   "name": "ICICI Bank"},
    "HINDUNILVR":   {"token": 356865,    "name": "Hindustan Unilever"},
    "SBIN":         {"token": 779521,    "name": "State Bank of India"},
    "BHARTIARTL":   {"token": 2714625,   "name": "Bharti Airtel"},
    "KOTAKBANK":    {"token": 492033,    "name": "Kotak Mahindra Bank"},
    "ITC":          {"token": 424961,    "name": "ITC Ltd"},
    "BAJFINANCE":   {"token": 81153,     "name": "Bajaj Finance"},
    "LT":           {"token": 2939649,   "name": "Larsen & Toubro"},
    "DMART":        {"token": 5097729,   "name": "Avenue Supermarts"},
    "SUNPHARMA":    {"token": 857857,    "name": "Sun Pharma"},
    "TITAN":        {"token": 897537,    "name": "Titan Company"},
    "MARUTI":       {"token": 2815745,   "name": "Maruti Suzuki"},
    "ASIANPAINT":   {"token": 60417,     "name": "Asian Paints"},
    "WIPRO":        {"token": 969473,    "name": "Wipro"},
    "AXISBANK":     {"token": 1510401,   "name": "Axis Bank"},
    "ULTRACEMCO":   {"token": 2952193,   "name": "UltraTech Cement"},
    "POWERGRID":    {"token": 3834113,   "name": "Power Grid Corp"},
    "NTPC":         {"token": 2977281,   "name": "NTPC Ltd"},
    "M&M":          {"token": 519937,    "name": "Mahindra & Mahindra"},
    "ADANIPORTS":   {"token": 3861249,   "name": "Adani Ports"},
    "TATASTEEL":    {"token": 895745,    "name": "Tata Steel"},
}

# ── Product Type Mapping ───────────────────────────────────────────────────
# MIS for intraday, CNC for delivery/swing
INTRADAY_PRODUCT = "MIS"
SWING_PRODUCT = "CNC"

# ── Exchange ───────────────────────────────────────────────────────────────
EXCHANGE = "NSE"

# ── Database ───────────────────────────────────────────────────────────────
DB_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "trader.db")
LOG_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "trader.log")

# ── Telegram Alerts ────────────────────────────────────────────────────────
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

# ── Backtest ───────────────────────────────────────────────────────────────
BACKTEST_START_DATE = os.getenv("BACKTEST_START_DATE", "2025-01-01")
BACKTEST_END_DATE = os.getenv("BACKTEST_END_DATE", "2025-06-30")
BACKTEST_INITIAL_CAPITAL = float(os.getenv("BACKTEST_INITIAL_CAPITAL", "100000"))


def get_product():
    """Returns the Kite product type based on trading mode."""
    return INTRADAY_PRODUCT if TRADING_MODE == "intraday" else SWING_PRODUCT


def get_symbol_token(symbol: str) -> int:
    """Returns the instrument token for a given symbol."""
    return STOCK_UNIVERSE[symbol]["token"]


def get_all_tokens() -> list:
    """Returns all instrument tokens in the universe."""
    return [s["token"] for s in STOCK_UNIVERSE.values()]
