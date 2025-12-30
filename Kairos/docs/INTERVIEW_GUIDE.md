# Interview Cheat Sheet: Trading System Improvements

Quick reference for defending all system enhancements in a technical interview.

---

## 1. Sharpe Ratio Correction

**Problem**: Original Sharpe used per-trade PnL returns.

**Why Wrong**:
- Per-trade returns ignore holding period
- A trade lasting 1 hour vs 1 week have same "return" but vastly different risk exposure
- Per-trade Sharpe inflates results because it undercounts volatility

**Correct Method**:
```
Sharpe = (mean(equity_returns) / std(equity_returns)) × √(periods_per_year)
```

**Annualization**:
- 15m timeframe = 365 × 24 × 4 = **35,040 periods/year**

**Interview Defense**:
> "Sharpe ratio measures risk-adjusted returns over time. Per-trade Sharpe is incorrect because it doesn't account for capital being at risk during different holding periods. A strategy with 10 short trades vs 10 long trades could show identical per-trade returns but vastly different actual risk exposure. Equity curve returns capture this correctly."

---

## 2. Max Drawdown Calculation

**Problem**: Original computed from trade-level data.

**Correct Method**:
```python
running_max = equity_curve.expanding().max()
drawdown = (equity - running_max) / running_max
max_dd = drawdown.min()
```

**Interview Defense**:
> "Drawdown must come from the equity curve because it represents actual capital at risk. Trade-level drawdown misses intra-trade movements - if a position drops 20% before recovering to break-even, trade-level analysis shows 0% drawdown while reality was 20%."

---

## 3. Volatility-Adjusted TP/SL

**Enhancement**: Dynamic sizing based on market regime.

| Regime | TP Adjustment | SL Adjustment | Rationale |
|--------|---------------|---------------|-----------|
| VOL_EXPANSION | ×1.3 (wider) | ×0.8 (tighter) | Capture large moves, limit whipsaw exposure |
| VOL_CONTRACTION | ×0.8 (tighter) | ×1.2 (wider) | Take quick profits, avoid noise stops |
| TREND | ×1.1 (wider) | ×1.0 | Let winners run |
| CHOP | ×0.9 (tighter) | ×1.1 | Quick exits, wider stops for noise |

**Determinism Guarantee**:
- Same regime → same multipliers → same TP/SL
- No randomness, no look-ahead
- Regime determined from closed candle data only

**Interview Defense**:
> "This is adaptive, not curve-fit. We're adjusting risk parameters to market conditions using deterministic rules. High volatility means larger moves are possible (hence wider TP) but whipsaws are more likely (hence tighter SL). The multipliers are symmetric around base values and apply identically in backtest and live."

---

## 4. Regime Classification

**Regimes**:
- `VOL_EXPANSION`: ATR > 1.3× average ATR
- `VOL_CONTRACTION`: ATR < 0.7× average ATR  
- `TREND_UP`: Price > EMA200 and RSI > 50
- `TREND_DOWN`: Price < EMA200 and RSI < 50
- `CHOP`: None of above

**Why Important**:
- Allows post-hoc analysis of strategy performance by regime
- Enables conditional risk management
- Provides context for trade decisions

**Interview Defense**:
> "Regime classification helps understand when the strategy works well and when it struggles. This isn't adding alpha - it's improving observability and risk management. All classification uses closed candle data, maintaining determinism."

---

## 5. Parity Diagnostics

**Enhanced Mismatch Categories**:
- `mismatches_by_index`: Extra/missing trades
- `mismatches_by_direction`: LONG/SHORT confusion (CRITICAL)
- `mismatches_by_price`: Outside 15bps tolerance
- `mismatches_by_timestamp`: Outside 15-minute window

**Direction Mismatch = Critical Failure**:
> "If backtest says LONG but live says SHORT, we have logic drift. This MUST be zero for valid parity."

**Interview Defense**:
> "Granular mismatch categorization helps debug parity failures quickly. Direction mismatches indicate logic drift and are fatal. Price mismatches within tolerance are expected due to slippage. The 15bps threshold is standard institutional tolerance."

---

## 6. Why NOT Per-Trade Metrics?

| Metric | Per-Trade | Equity-Curve | Issue |
|--------|-----------|--------------|-------|
| Sharpe | ✗ Wrong | ✓ Correct | Ignores time-in-market |
| Drawdown | ✗ Wrong | ✓ Correct | Misses intra-trade DD |
| Volatility | ✗ Wrong | ✓ Correct | Underestimates risk |

**Key Insight**:
> "The fundamental unit of risk is capital × time, not trades. A strategy that holds positions for 1 week has different risk than one holding for 1 hour, even with identical trade outcomes."

---

## 7. Execution Parity Protections

**Guarantees**:
1. Same Strategy class used by backtest and live
2. All indicators precomputed from closed candles
3. No `if backtest` conditionals in strategy
4. One position at a time (deterministic state)
5. Regime multipliers are identical in both environments

**How to Verify**:
```bash
python -m src.backtesting.runner   # Generate backtest trades
python -m src.trading.executor      # Generate live trades
python -m src.utils.matcher         # Compare parity
```

**Expected Result**:
- 100% direction match
- >95% price match within 15bps
- Zero direction mismatches

---

## Quick Interview Phrases

1. **"Why equity curve Sharpe?"**
   > "Because risk is capital × time, not just trade outcomes."

2. **"Isn't dynamic TP/SL curve-fitting?"**
   > "No - multipliers are fixed and symmetric, applied identically in backtest and live."

3. **"How do you ensure parity?"**
   > "Single Strategy class, precomputed indicators, closed candles only, no environment conditionals."

4. **"What if direction mismatches occur?"**
   > "That's a critical failure - it means the core logic is different between environments. Must investigate immediately."

5. **"Why 35,040 periods for annualization?"**
   > "15-minute bars: 365 days × 24 hours × 4 periods/hour = 35,040 periods/year."
