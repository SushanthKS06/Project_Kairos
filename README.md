# Multi-Timeframe Trading System

A production-ready Python trading system implementing a deterministic multi-timeframe strategy with full backtesting and Binance Testnet live execution capabilities.

## Strategy Overview

This system implements a rule-based, deterministic trading strategy using multiple timeframes:

| Component | Specification |
|-----------|---------------|
| Entry Timeframe | 15-minute candles |
| Confirmation Timeframe | 1-hour candles |
| Indicators | RSI(14), EMA(200), ATR(14) |
| Position Sizing | 0.5% equity risk / ATR |
| Take Profit | +2 × ATR(14) |
| Stop Loss | -1 × ATR(14) |

### Entry Conditions

**Long Entry:**
- 1h close > EMA(200)
- RSI(14) crosses upward through 30 on 15m
- No active position

**Short Entry:**
- 1h close < EMA(200)
- RSI(14) crosses downward through 70 on 15m
- No active position

### Exit Conditions

- Take-profit hit (+2 × ATR)
- Stop-loss hit (-1 × ATR)
- RSI returns to neutral zone (40-60)
- One position at a time for deterministic behavior

## Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                  SHARED STRATEGY CORE                        │
│                                                              │
│  ┌─────────────────────────────────────────────────────┐    │
│  │         MultiTimeframeStrategy                       │    │
│  │  - generate_signal(bar, position) → Signal          │    │
│  │  - compute_position_size(equity, atr) → float       │    │
│  │  - get_exit_levels(entry, atr, direction) → TP/SL   │    │
│  └─────────────────────────────────────────────────────┘    │
│                         ▲                                    │
│                         │                                    │
│         ┌───────────────┴───────────────┐                   │
│         │                               │                    │
│  ┌──────┴──────┐              ┌─────────┴────────┐          │
│  │  BACKTEST   │              │  LIVE TRADING    │          │
│  │   Runner    │              │    Executor      │          │
│  │             │              │                  │          │
│  │ - Precompute│              │ - Poll OHLCV     │          │
│  │   indicators│              │ - Detect closed  │          │
│  │ - Simulate  │              │   candles        │          │
│  │   fills     │              │ - Execute via    │          │
│  │ - Track PnL │              │   REST API       │          │
│  └──────┬──────┘              └─────────┬────────┘          │
│         │                               │                    │
│         ▼                               ▼                    │
│  backtest_trades.csv            live_trades.csv             │
│                                                              │
└─────────────────────────────────────────────────────────────┘
```

### Key Architecture Decisions

1. **Single Strategy Class**: The `MultiTimeframeStrategy` class is the SINGLE SOURCE OF TRUTH for all trading logic. Both backtesting and live execution call the same `generate_signal()` method.

2. **Precomputed Indicators**: All indicators (RSI, EMA, ATR) are computed before feeding data to the strategy, ensuring no calculation differences between environments.

3. **Closed Candles Only**: Both backtest and live modes process only fully closed candles, eliminating timing-related discrepancies.

4. **No Conditional Logic**: The strategy code contains no "if backtest" conditions. Environment differences are handled at the execution layer.

## Project Structure

```
project/
├── README.md                    # This file
├── requirements.txt             # Dependencies
├── config/
│   └── config.py               # Centralized configuration
├── src/
│   ├── strategy/
│   │   ├── base.py             # Base strategy interface
│   │   └── multi_tf.py         # Multi-timeframe implementation
│   ├── backtesting/
│   │   ├── runner.py           # Backtest execution
│   │   └── analyzer.py         # Performance analysis
│   ├── trading/
│   │   ├── exchange.py         # Binance REST wrapper
│   │   └── executor.py         # Live execution logic
│   └── utils/
│       ├── data.py             # Data management
│       ├── logger.py           # Structured logging
│       └── matcher.py          # Trade parity matching
└── data/
    ├── backtest_trades.csv     # Backtest results
    ├── live_trades.csv         # Live trading results
    └── parity_report.txt       # Parity validation report
```

## Installation

```bash
# Clone or navigate to project directory
cd project

# Create virtual environment (recommended)
python -m venv venv
.\venv\Scripts\activate  # Windows
source venv/bin/activate  # Linux/Mac

# Install dependencies
pip install -r requirements.txt
```

## Configuration

### Environment Variables

Set your Binance Testnet API credentials:

```bash
# Windows PowerShell
$env:BINANCE_TESTNET_API_KEY = "your_api_key"
$env:BINANCE_TESTNET_SECRET = "your_secret_key"

# Linux/Mac
export BINANCE_TESTNET_API_KEY="your_api_key"
export BINANCE_TESTNET_SECRET="your_secret_key"
```

### Getting Testnet Credentials

1. Go to [Binance Testnet](https://testnet.binance.vision/)
2. Log in with GitHub
3. Generate API keys
4. Set environment variables as shown above

### Configuration Options

Edit `config/config.py` to customize:

- Trading pair (`SYMBOL`)
- Timeframes (`TIMEFRAME_ENTRY`, `TIMEFRAME_CONFIRMATION`)
- Indicator periods (`RSI_PERIOD`, `EMA_PERIOD`, `ATR_PERIOD`)
- Risk parameters (`RISK_PER_TRADE`, `ATR_TP_MULTIPLIER`, `ATR_SL_MULTIPLIER`)
- Execution settings (`POLL_INTERVAL_SECONDS`, `LIMIT_ORDER_TIMEOUT_SECONDS`)

## Usage

### Quick Start - Full Parity Validation Workflow

This is the **recommended professional workflow** for validating execution parity:

```bash
# Step 1: Run live trading session
python -m src.trading.executor
# Press Ctrl+C after some trades are executed
# Output: data/live_trades.csv

# Step 2: Download historical data for the live session dates  
# (System will auto-detect dates from live_trades.csv)
python -m src.utils.historical_data BTCUSDT 15m 2025-12-30 2025-12-30
python -m src.utils.historical_data BTCUSDT 1h 2025-12-30 2025-12-30

# Step 3: Backtest the SAME time window as live
python -m src.backtesting.runner --live-window
# Output: data/backtest_trades_2025-12-30_2025-12-30.csv

# Step 4: Run parity matcher with auto-detection
python -m src.utils.matcher --auto
# Output: data/parity_report.txt, data/parity_diagnostics.json
```

### Running Backtest

```bash
# Default: Full sample data backtest
python -m src.backtesting.runner

# Date-ranged backtest with real historical data
python -m src.backtesting.runner --start 2025-12-25 --end 2025-12-31

# Auto-match live trading window
python -m src.backtesting.runner --live-window

# Force sample data even with dates
python -m src.backtesting.runner --sample
```

**Output:**
- Console logs showing trade execution
- `data/backtest_trades.csv` or `data/backtest_trades_<start>_<end>.csv`
- Performance metrics summary

### Analyzing Backtest Results

```bash
python -m src.backtesting.analyzer
```

**Output:**
- Detailed performance report
- Metrics: Sharpe ratio, max drawdown, win rate, profit factor

### Running Live Trading

```bash
python -m src.trading.executor
```

**Important Notes:**
- Ensure API credentials are set
- Uses Binance Testnet (no real funds)
- Press Ctrl+C to stop gracefully
- Trades saved to `data/live_trades.csv`

### Downloading Historical Data

```bash
# Download 15m candles for specific date range
python -m src.utils.historical_data BTCUSDT 15m 2025-12-25 2025-12-31

# Download 1h candles for same range
python -m src.utils.historical_data BTCUSDT 1h 2025-12-25 2025-12-31

# Use testnet data
python -m src.utils.historical_data BTCUSDT 15m 2025-12-30 2025-12-30 --testnet
```

**Features:**
- Automatic pagination for long date ranges
- Local caching (skip download if file exists)
- Saves to `data/history/{symbol}_{timeframe}_{start}_{end}.csv`

### Running Parity Check

```bash
# Auto-detect matching backtest file (RECOMMENDED)
python -m src.utils.matcher --auto

# Compare current session with default backtest
python -m src.utils.matcher

# Use specific dated backtest file
python -m src.utils.matcher --backtest backtest_trades_2025-12-30_2025-12-30.csv

# List all available sessions
python -m src.utils.matcher --list

# Compare specific archived session
python -m src.utils.matcher --session data/archive/live_trades_20241229_1430.csv

# Compare most recent archived session
python -m src.utils.matcher --latest
```

**Output:**
- Comparison of backtest vs live trades
- Match rate statistics  
- Mismatch reasons
- Parity verdict (PERFECT_PARITY, PARTIAL_PARITY, NO_PARITY)

## Parity Validation Methodology

### Timestamp-Based Matching (Professional Grade)

**Critical Design Decision**: We use TIMESTAMP-BASED matching, NOT index-based matching.

#### Why Index-Based Matching is Wrong

Index-based matching assumes:
- Both backtest and live execute exactly N trades
- Trades occur in identical order
- No missed executions

**All three assumptions are violated in live trading** due to:
- Network errors
- Exchange downtime  
- Different time windows
- Partial fills or rejections

#### Our Approach: Nearest Timestamp Matching

**Algorithm:**
```python
for each backtest_trade:
    find nearest live_trade where:
        |live.entry_time - backtest.entry_time| <= 15 minutes
    if found:
        validate direction, price within tolerance
        classify as PERFECT_MATCH or PARTIAL_MATCH
    else:
        mark as UNMATCHED
```

**Alignment Tolerance**: ±15 minutes (1 candle)
- Accounts for 10-second polling delay
- Handles network latency (1-3 seconds)
- Allows clock skew between systems
- Ensures we compare trades from the SAME MARKET MOMENT

**Price Tolerance**: ≤15 basis points (0.15%)
- Bid-ask spread: ~1-5 bps
- Market order slippage: ~2-10 bps  
- Total realistic variance: ~15 bps

#### Match Classifications

| Category | Criteria | Meaning |
|----------|----------|---------|
| `PERFECT_MATCH` | Direction ✓, Price ✓, Timing ✓ | Full parity |
| `MATCH_DIRECTION_TIME_ONLY` | Direction ✓, Timing ✓, Price ✗ | Price slippage |
| `MATCH_PRICE_TIME_ONLY` | Price ✓, Timing ✓, Direction ✗ | **CRITICAL ERROR** |
| `MATCH_DIRECTION_ONLY` | Direction ✓, Price ✗, Timing ✗ | Significant deviation |
| `NO_MATCH` | None match | **Investigate immediately** |

**Direction mismatch (LONG vs SHORT) = critical failure requiring debugging.**

### Complete Parity Validation Workflow

**Step 1: Run full historical backtest**
```bash
python -m src.backtesting.runner
# Output: backtest_trades.csv with 26 trades (sample data)
```

**Step 2: Run live trading session**
```bash
python -m src.trading.executor
# Let it run for sufficient time to collect trades
# Press Ctrl+C to stop
# Output: live_trades.csv with real-time trades
```

**Step 3: Backtest the SAME window as live (critical!)**
```bash
# Auto-detect live session dates and backtest same period
python -m src.backtesting.runner --live-window

# OR manually specify dates
python -m src.backtesting.runner --start 2024-12-30 --end 2024-12-31
```

**Step 4: Run matcher for parity validation**
```bash
python -m src.utils.matcher
```

**Step 5: Review diagnostics**
```bash
# Human-readable report
cat data/parity_report.txt

# Programmatic analysis
cat data/parity_diagnostics.json
```

### Example Parity Report (Timestamp-Based)

```
======================================================================
TRADE PARITY VALIDATION REPORT (TIMESTAMP-BASED MATCHING)
======================================================================
Generated: 2024-12-30 15:26:24

SUMMARY
--------------------------------------------------
Total Backtest Trades:    26
Total Live Trades:        26  
Perfect Matches:          24
Match Rate:               92.3%
Live Session:             live_trades.csv

PRICE TOLERANCE (≤15 bps)
--------------------------------------------------
Mean Price Diff (bps):    3.45
Max Price Diff (bps):     12.80
Std Price Diff (bps):     2.15

TIMING ANALYSIS (≤900s tolerance)
--------------------------------------------------
Mean Timing Diff (sec):   2.8
Max Timing Diff (sec):    8.5
Std Timing Diff (sec):    1.9

MISMATCH BREAKDOWN
--------------------------------------------------
Trade Count Mismatches:   2
Direction Mismatches:     0  ← CRITICAL: Should be 0
Price Mismatches:         2
Timestamp Mismatches:     0

PARTIAL MATCHES
--------------------------------------------------
Direction Match Only:     0
Time Match Only:          0
Price Match Only:         0

UNMATCHED BACKTEST TRADES
--------------------------------------------------
  Trade #24: LONG @ 53500.00 on 2024-12-30 18:00:00
  Trade #25: SHORT @ 53200.00 on 2024-12-30 19:15:00

======================================================================
PARITY VERDICT
======================================================================
[PARTIAL_PARITY]
Some backtest trades matched with live trades.
Review mismatches for potential issues.

LIKELY CAUSES:
- Different time windows between backtest and live
- Live session too short to capture all signals
- Network errors preventing live execution
======================================================================
```

### Interview Defense: Why Timestamp Matching?

> **Q: Why not match trades by index?**
>
> A: Index-based matching assumes both backtest and live generate exactly the same number of trades in the same order. This is unrealistic. Consider:
> - If live has network error → 1 missed trade → all subsequent indices are off-by-one
> - If live runs for shorter period → trade count mismatch
> - If strategy generates signal but execution fails → parity broken
>
> Timestamp matching sidesteps all of this by asking: "Did a trade occur at approximately THE SAME TIME in both environments?" This is the ONLY valid comparison for verifying execution parity.

## Session Log Rotation

### How It Works

Each live trading session automatically manages trade logs:

1. **On Session Start**: If `data/live_trades.csv` exists with trades, it's moved to archive
2. **Archive Naming**: `data/archive/live_trades_YYYYMMDD_HHMM.csv`
3. **Fresh CSV**: New empty `live_trades.csv` created with headers
4. **Session End**: Current session's trades saved (even if zero trades)

### Example Archive Structure

```
data/
├── live_trades.csv                    # Current session (may be empty)
└── archive/
    ├── live_trades_20241229_2100.csv  # Previous session 1
    ├── live_trades_20241229_1430.csv  # Previous session 2
    └── live_trades_20241228_0900.csv  # Previous session 3
```

### Logging Output

```
[ARCHIVE] old_log=data/live_trades.csv -> new_path=data/archive/live_trades_20241229_2100.csv
[SESSION] created new live_trades.csv for session 20241229_213012
```

### Why This Preserves Parity

- **File I/O only**: No impact on strategy logic
- **Deterministic**: Same start time = same archive name
- **No data mixing**: Each session is isolated
- **Matcher selection**: Can compare any session to backtest

## Execution Parity

### How Parity is Guaranteed

1. **Same Strategy Instance**: Both environments use `MultiTimeframeStrategy.generate_signal()`
   
2. **Identical Input Format**: Both receive `pd.Series` with same columns:
   - `timestamp`, `close`, `rsi`, `rsi_prev`, `atr`, `close_1h`, `ema200_1h`

3. **Deterministic Indicators**: Precomputed from closed candles, no recalculation drift

4. **No Intra-candle Data**: Decisions made only on candle close

### Expected Deviations

Some acceptable differences between backtest and live:

| Deviation | Reason | Tolerance |
|-----------|--------|-----------|
| Entry Price | Slippage, execution timing | ≤15 bps |
| Entry Time | Candle close detection latency | ≤15m window |
| Trade Count | Market conditions, connectivity | Should match |

### Parity Report Example

```
============================================================
TRADE PARITY VALIDATION REPORT
============================================================
Generated: 2024-12-29 18:00:00

SUMMARY
----------------------------------------
Total Backtest Trades:    25
Total Live Trades:        25
Matched Trades:           24
Match Rate:               96.0%

DIRECTION MATCHING
----------------------------------------
Direction Matches:        25
Direction Match Rate:     100.0%

PRICE TOLERANCE (15 bps)
----------------------------------------
Within Tolerance:         24
Tolerance Rate:           96.0%
Avg Price Diff (bps):     5.2
Max Price Diff (bps):     18.1

============================================================
PARITY VERDICT
============================================================
⚠ NEAR PARITY (>95% match)
Minor discrepancies within acceptable limits.
============================================================
```

## Logging

The system uses structured logging with tags:

```
[DATA] 2024-01-15 09:00:00 | TF=15m | close=45000.00 | ema200=44500.00 | rsi14=28.50 | atr14=250.00
[SIGNAL] 2024-01-15 09:00:00 | action=LONG | reason=Long entry: 1h close > EMA200, RSI crossed up through 30
[ORDER_SUBMIT] type=LIMIT | side=BUY | price=45000.00 | qty=0.001000 | order_id=12345
[ORDER_FILL] avg_price=45001.25 | qty=0.001000 | sl=44750.00 | tp=45500.00 | order_id=12345
[EXIT] reason=TAKE_PROFIT | entry=45001.25 | exit=45500.00 | pnl=0.50 | pnl_pct=1.11%
[PERF] equity=$10500.00 | sharpe=1.85 | drawdown=-2.50%
[REGIME] 2024-01-15 09:00:00 | regime=TREND_UP | vol_ratio=1.05 | trend=BULLISH
[VAL] Trade#1_DIRECTION=PASS | BT=LONG, LV=LONG
```

## Enhanced Metrics (v2.0)

### Corrected Sharpe Ratio

The original implementation computed Sharpe from per-trade returns, which is **incorrect**.

**Problem with per-trade Sharpe:**
- Ignores holding period (a 1-hour trade vs 1-week trade show same "return")
- Underestimates volatility by not accounting for time-in-market
- Inflates Sharpe values

**Correct implementation (now used):**
```
Sharpe = (mean(equity_returns) / std(equity_returns)) × √(periods_per_year)
```

**Annualization:** 15m bars = 365 × 24 × 4 = **35,040 periods/year**

### Regime Classification

Trades are now tagged with market regime:

| Regime | Condition | Implication |
|--------|-----------|-------------|
| `VOL_EXPANSION` | ATR > 1.3× average | Breakout potential |
| `VOL_CONTRACTION` | ATR < 0.7× average | Consolidation |
| `TREND_UP` | Price > EMA200, RSI > 50 | Bullish trend |
| `TREND_DOWN` | Price < EMA200, RSI < 50 | Bearish trend |
| `CHOP` | None of above | Sideways/noisy |

### Volatility-Adjusted TP/SL

Exit levels are now dynamically adjusted based on regime:

| Regime | TP Adjustment | SL Adjustment | Rationale |
|--------|---------------|---------------|-----------|
| VOL_EXPANSION | ×1.3 | ×0.8 | Capture large moves, limit whipsaw |
| VOL_CONTRACTION | ×0.8 | ×1.2 | Quick profits, avoid noise stops |
| TREND | ×1.1 | ×1.0 | Let winners run |
| CHOP | ×0.9 | ×1.1 | Quick exits, wider stops |

**Determinism guarantee:** Same regime → same multipliers → identical in backtest and live.

### Enhanced Parity Diagnostics

Mismatches are now categorized:
- `mismatches_by_index`: Extra/missing trades
- `mismatches_by_direction`: LONG/SHORT confusion (CRITICAL)
- `mismatches_by_price`: Outside 15bps tolerance
- `mismatches_by_timestamp`: Outside 15-minute window

**Direction mismatch = critical failure requiring investigation.**

## Interview Explanation Notes

### Design Decisions

1. **Why Single Strategy Class?**
   - Eliminates logic drift between environments
   - Single source of truth simplifies debugging
   - Changes automatically apply to both modes

2. **Why Precompute Indicators?**
   - Ensures identical values in backtest and live
   - No floating-point drift from different calculation orders
   - Clear separation of data preparation and signal generation

3. **Why Limit-First Order Execution?**
   - Reduces slippage for better execution quality
   - 3-second timeout balances speed vs. cost
   - Market fallback ensures fills when needed

4. **Why 15bps Price Tolerance?**
   - Accounts for realistic execution slippage
   - Consistent with institutional trading standards
   - Loose enough to avoid false negatives

### Trade-offs Made

1. **Polling vs WebSocket**
   - Chose REST polling for simplicity and reliability
   - 10-second interval acceptable for 15m candles
   - WebSocket would add complexity without significant benefit for this timeframe

2. **ATR-based Sizing**
   - Volatility-adjusted positions improve risk consistency
   - Trade-off: smaller positions in high volatility
   - Benefit: consistent dollar risk per trade

3. **One Position at a Time**
   - Simplifies position tracking
   - Ensures deterministic behavior
   - Trade-off: may miss pyramid opportunities

## Troubleshooting

### Common Issues

**"Insufficient balance" error:**
- Ensure Testnet account has USDT balance
- Check API key permissions include trading

**No trades generated:**
- Verify market conditions meet entry criteria
- Check indicator calculations with verbose logging
- Review RSI and EMA values in logs

**Parity mismatch:**
- Compare timestamps between environments
- Verify data alignment is correct
- Check for connectivity issues during live trading

## License

This project is for educational and interview demonstration purposes.
