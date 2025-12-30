"""
Configuration Module for Multi-Timeframe Trading System

Centralized configuration for all system parameters including
exchange settings, strategy parameters, and risk management.
"""

import os
from pathlib import Path

# =============================================================================
# PROJECT PATHS
# =============================================================================
PROJECT_ROOT = Path(__file__).parent.parent
DATA_DIR = PROJECT_ROOT / "data"
DATA_DIR.mkdir(exist_ok=True)

BACKTEST_TRADES_FILE = DATA_DIR / "backtest_trades.csv"
LIVE_TRADES_FILE = DATA_DIR / "live_trades.csv"
PARITY_REPORT_FILE = DATA_DIR / "parity_report.txt"

# =============================================================================
# BINANCE TESTNET CONFIGURATION
# =============================================================================
# Get API keys from environment variables for security
BINANCE_TESTNET_API_KEY = os.getenv("BINANCE_TESTNET_API_KEY", "rBBoansaYfaN1YcYsgA7qYpzzzhQ4zLX8nXJnLIgNZqcUNYX9k37QRbVIC0KnNmH")
BINANCE_TESTNET_SECRET = os.getenv("BINANCE_TESTNET_SECRET", "l0rgzKsUPmTSMZEm17XlU2FW3yBrDcpKcrg0SXv8iYxAQsyZBRGSkAkehjXZgbgG")

# Binance Testnet endpoints
BINANCE_TESTNET_URL = "https://testnet.binance.vision"
BINANCE_TESTNET_FUTURES_URL = "https://testnet.binancefuture.com"

# =============================================================================
# TRADING PAIR CONFIGURATION
# =============================================================================
SYMBOL = "BTC/USDT"
BASE_CURRENCY = "BTC"
QUOTE_CURRENCY = "USDT"

# =============================================================================
# TIMEFRAME CONFIGURATION
# =============================================================================
TIMEFRAME_ENTRY = "15m"         # Entry signal timeframe
TIMEFRAME_CONFIRMATION = "1h"   # Confirmation filter timeframe

# Timeframe in minutes for calculations
TIMEFRAME_ENTRY_MINUTES = 15
TIMEFRAME_CONFIRMATION_MINUTES = 60

# =============================================================================
# INDICATOR PARAMETERS
# =============================================================================
RSI_PERIOD = 14
EMA_PERIOD = 200
ATR_PERIOD = 14

# RSI Thresholds
RSI_OVERSOLD = 30       # Long entry when RSI crosses up through this
RSI_OVERBOUGHT = 70     # Short entry when RSI crosses down through this
RSI_NEUTRAL_LOW = 40    # Lower bound of neutral zone
RSI_NEUTRAL_HIGH = 60   # Upper bound of neutral zone

# =============================================================================
# POSITION SIZING & RISK MANAGEMENT
# =============================================================================
RISK_PER_TRADE = 0.005    # 0.5% of account equity per trade
ATR_TP_MULTIPLIER = 2.0   # Take profit = entry +/- (ATR * multiplier)
ATR_SL_MULTIPLIER = 1.0   # Stop loss = entry -/+ (ATR * multiplier)

# Initial account equity for backtesting
INITIAL_EQUITY = 10000.0  # USDT

# =============================================================================
# EXECUTION PARAMETERS
# =============================================================================
# Live trading polling interval
POLL_INTERVAL_SECONDS = 10

# Order execution timeout for limit orders before switching to market
LIMIT_ORDER_TIMEOUT_SECONDS = 3

# Price tolerance for parity matching (basis points)
PRICE_TOLERANCE_BPS = 15

# =============================================================================
# BACKTESTING PARAMETERS
# =============================================================================
# Historical data range for backtesting
BACKTEST_START_DATE = "2024-01-01"
BACKTEST_END_DATE = "2024-12-31"

# Number of candles to fetch for warmup (EMA200 needs at least 200)
WARMUP_CANDLES = 250

# =============================================================================
# LOGGING CONFIGURATION
# =============================================================================
LOG_LEVEL = "INFO"
LOG_FORMAT = "[%(levelname)s] %(asctime)s - %(message)s"
LOG_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"

# Enable detailed trade logging
VERBOSE_LOGGING = True
