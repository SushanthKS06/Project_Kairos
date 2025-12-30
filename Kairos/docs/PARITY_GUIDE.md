# Parity Validation Guide: Achieving High Execution Parity

## The Golden Rule of Parity
**"You cannot compare apples to oranges."**

To achieve high parity (PERFECT_MATCH or PARTIAL_MATCH), your backtest **MUST** cover the exact same market conditions as your live trading session.

## Data Requirements checklist

### 1. Exact Time Window Match
If you ran live trading from **10:00 UTC to 14:00 UTC**, you **must** run your backtest on data from exactly **10:00 UTC to 14:00 UTC** (or slightly wider, e.g., 09:00 to 15:00).

- **Wrong**: Live trade at 12:15, Backtest data ends at 10:00.
  - *Result*: NO_PARITY (Live trade exists, Backtest trade missing).
- **Correct**: Live trade at 12:15, Backtest data covers 12:00-13:00.
  - *Result*: MATCH (Both system see the same candle).

### 2. Same Data Source
- Use `src.utils.historical_data` to fetch from **Binance**.
- Ensure you use the same exchange rules (Spot vs Futures).
- Testnet data often differs from Mainnet. If you traded on Testnet, you ideally need Testnet historical data (which is hard to get).
  - *Professional Solution*: We use Mainnet data for backtesting and compare it against Mainnet live trading. For Testnet validation, we accept some price deviations but verify timing/logic.

### 3. Data Availability Latency
- **Real-Time Issue**: If you trade at 12:00 and try to download historical data at 12:01, the exchange API might not have the 12:00 candle ready yet.
- **Solution**: Wait for candles to close and settle (e.g., 1-2 hours) before downloading historical data for parity checks.

## Step-by-Step for High Parity

1.  **Run Live Session**:
    ```bash
    python -m src.trading.executor
    # Let it run for 4-8 hours.
    # Note the start/end times (e.g., Jan 5th 08:00 to 16:00)
    ```

2.  **Wait**:
    Wait ~1 hour after stopping.

3.  **Download Historical Data**:
    ```bash
    # Download data covering the EXACT live session
    python -m src.utils.historical_data BTCUSDT 15m 2025-01-05 2025-01-05
    python -m src.utils.historical_data BTCUSDT 1h 2025-01-05 2025-01-05
    ```

4.  **Run Backtest**:
    ```bash
    python -m src.backtesting.runner --start 2025-01-05 --end 2025-01-05
    ```

5.  **Run Matcher**:
    ```bash
    python -m src.utils.matcher --auto
    ```

## Why Your Synthetic Test Failed (Example)
In your manual CSVs:
- **Live Trades**: Dec 28-30
- **Backtest**: Dec 01-30
- **Mismatch**: The specific prices and timestamps didn't align perfectly because they were manually generated.
- **Verdict**: NO_PARITY is the correct, safe result for mismatched data.

**Real high parity only comes from real, overlapping data.**
