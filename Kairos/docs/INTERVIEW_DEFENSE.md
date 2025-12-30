# Interview Defense Notes
## Multi-Timeframe Trading System with Execution Parity

---

## 1. EXECUTION PARITY GUARANTEE

### Design Principle
**Same code path in backtest and live ensures identical signal generation.**

### Implementation
- **Single Strategy Class**: [`MultiTimeframeStrategy`](file:///d:/Project_Kairos/Kairos/src/strategy/multi_tf.py) used in both modes
- **Identical Indicators**: Same pandas calculations in both paths
- **Bar-Open Execution**: Only fully closed candles processed
- **No Peeking**: Current bar not included in indicator calculations

### Verification Method
```
1. Run backtest on historical data
2. Run live trading on same time window
3. Use timestamp-based matcher to validate trades match
```

### Interview Q&A

**Q: How do you guarantee backtest and live generate the same signals?**

> A: We use a single strategy class for both modes. The `generate_signal()` method receives identically-prepared DataFrame rows in both backtest and live. The only difference is the data source (historical vs real-time), but the decision logic is byte-for-byte identical.

**Q: What about look-ahead bias?**

> A: Our system processes only closed candles. In backtesting, we iterate through historical bars sequentially. In live mode, we poll every 10 seconds but only act when a new 15-minute candle closes. Current bar data is never used for decisions until it's complete.

**Q: How do you handle indicator warmup?**

> A: Both backtest and live load 200+ historical candles before starting. This ensures EMAs, RSI, and ATR have sufficient data for accurate calculation. The warmup period is identical in both modes.

---

## 2. TIMESTAMP-BASED TRADE MATCHING

### Why Not Index-Based?

**Index-based matching assumes:**
- Both systems execute exactly N trades
- Trades occur in identical order
- No missed executions

**All three assumptions are violated in live trading** due to:
- Network errors
- Partial fills
- Exchange downtime
- Different data windows

### Our Approach: Nearest Timestamp Matching

**Algorithm:**
```python
for each backtest_trade:
    find nearest live_trade where:
        |live.entry_time - backtest.entry_time| <= 15 minutes
    if found:
        validate direction, price, timing
    else:
        mark as unmatched
```

**Interview Q&A**

**Q: Why ±15 minutes alignment tolerance?**

> A: Our strategy operates on 15-minute candles with bar-open execution semantics. We poll live data every 10 seconds. The ±15 min tolerance (1 candle) accounts for:
> - Polling delay (up to 10s)
> - Network latency (1-3s)
> - Clock skew between systems
>
> This tolerance ensures we compare trades from the **same market regime** while allowing realistic execution variance.

**Q: Why 15 basis points price tolerance?**

> A: BTC/USDT typically has:
> - Bid-ask spread: 1-5 bps on liquid timeframes
> - Slippage on market orders: 2-10 bps
> - Total execution variance: ~15 bps realistic
>
> A 15bps tolerance catches genuine price matching while allowing normal execution variance. Tighter tolerance would generate false negatives.

**Q: What if live trade occurs but backtest didn't?**

> A: This is tracked as an "unmatched live trade" and indicates:
> - Potential signal generation difference (requires debug)
> - Testnet-only market conditions
> - Data discrepancy between backtest and live feed
>
> We list all unmatched trades in the parity report for investigation.

---

## 3. EQUITY CURVE-BASED SHARPE RATIO

### Why Not Per-Trade Returns?

**Per-trade Sharpe is incorrect because:**
- Ignores time between trades
- Treats 1-hour hold same as 1-week hold
- Doesn't account for capital exposure

### Correct Methodology

```python
# 1. Build equity curve (time-indexed)
equity_curve = [equity_at_each_15min_bar]

# 2. Calculate periodic returns
returns = (equity[t] - equity[t-1]) / equity[t-1]

# 3. Annualize Sharpe
sharpe = (mean(returns) / std(returns)) * sqrt(periods_per_year)
```

**Periods per year** for 15m bars: `365 × 24 × 4 = 35,040`

### Interview Q&A

**Q: Why equity curve instead of trade-level returns?**

> A: Sharpe Ratio measures risk-adjusted return of the **capital deployment over time**. Consider:
> - Strategy makes 1 trade per week, 5% return each
> - Per-trade Sharpe looks great
> - But capital sits idle 99% of the time
>
> Equity curve Sharpe correctly penalizes low capital utilization and reflects true risk-adjusted performance.

**Q: Is 35,040 annualization factor correct?**

> A: Yes. With 15-minute bars:
> - 4 bars per hour
> - 96 bars per day
> - 35,040 bars per year
>
> This is the standard annualization for 15m data. Using 252 (trading days) would be wrong because we trade 24/7 crypto markets.

---

## 4. REGIME CLASSIFICATION

### Purpose
Different market regimes have different optimal strategies. We track regime context for each trade to understand edge sources.

### Regime Types

| Regime | Criteria | Expected Edge |
|--------|----------|---------------|
| `TREND_UP` | Strong upward EMA slope, moderate vol | Long bias |
| `TREND_DOWN` | Strong downward EMA slope, moderate vol | Short bias |
| `VOL_EXPANSION` | ATR >> average | Wide stops, larger moves |
| `VOL_CONTRACTION` | ATR << average | Tight stops, mean reversion |
| `CHOP` | Flat EMA slope, high vol | Low edge, avoid |

### Usage in Analysis

```python
# Regime-based performance breakdown
for regime in ['TREND_UP', 'TREND_DOWN', 'CHOP']:
    trades_in_regime = df[df.regime == regime]
    win_rate = trades_in_regime[trades_in_regime.pnl > 0].count() / len(trades_in_regime)
```

### Interview Q&A

**Q: How do you avoid regime overfitting?**

> A: Regime classification is **observation, not optimization**. We don't:
> - Filter trades based on regime
> - Use different parameters per regime
> - Cherry-pick favorable regimes
>
> Instead, we:
> - Tag every trade with current regime
> - Report performance across ALL regimes
> - Use it for post-hoc analysis only
>
> The strategy is regime-agnostic; classification helps explain variance.

---

## 5. POSITION SIZING & RISK MANAGEMENT

### Equity-Based Sizing

```python
position_size = (equity * risk_per_trade) / (entry_price * stop_distance_pct)
```

- `risk_per_trade = 2%` of current equity
- `stop_distance_pct = 0.85%` (volatility-adjusted)

### Why 2% Risk Per Trade?

> Standard professional risk management. With:
> - 50% win rate
> - 1.5:1 reward:risk
> - 2% risk per trade
>
> Drawdown is manageable even through 10-trade losing streaks.

### Interview Q&A

**Q: How do you handle position sizing in live vs backtest?**

> A: Identical calculation in both modes. Both use current equity and current ATR to compute position size dynamically. This ensures parity and realistic risk scaling.

**Q: What if stop loss is hit intra-candle?**

> A: In backtest, we check `high` and `low` of each candle against SL/TP levels. If breached, we exit at the SL/TP price, not bar close. This is conservative and realistic.
>
> In live, exchange handles stop-loss orders automatically, so execution is instant when triggered.

---

## 6. SAMPLE SIZE & STATISTICAL SIGNIFICANCE

### Current Limitations

**Backtest**: 26 trades over 24 hours
- Small sample size
- Limited regime diversity  
- Low statistical power

### Interview Defense

**Q: Can you trust results with only 26 trades?**

> A: No, 26 trades is insufficient for production deployment. This is a **proof-of-concept demonstrating:**
> - Technical execution parity
> - Correct signal generation
> - Risk management implementation
>
> For production, we would require:
> - Minimum 200+ trades
> - Multiple market regimes
> - Out-of-sample validation
> - Monte Carlo robustness testing

**Q: How would you increase sample size?**

> A: Multiple approaches:
> 1. **Longer backtest period**: Run 3-6 months vs 24 hours
> 2. **Multiple symbols**: BTC, ETH, BNB (with correlation adjustments)
> 3. **Walk-forward analysis**: Rolling window optimization
> 4. **Bootstrap resampling**: Generate synthetic samples from existing trades

---

## 7. SPREAD & SLIPPAGE EFFECTS

### Current Model

Backtest uses:
- Limit order entry (close price)
- Market order exit (close price)

Live uses:
- Limit order first (3s timeout)
- Market order fallback

### Realistic Assumptions

For BTC/USDT on 15m timeframe:
- Spread: ~0.01% (1 bps)
- Slippage: ~0.02-0.05% (2-5 bps)
- Total execution cost: ~0.06% per round-trip

### Impact on Thin-Edge Strategies

**Our strategy**: Average PnL% per trade ~0.2-0.5%

**Execution costs (0.06%) consume 12-30% of gross edge.**

This is acceptable but tight. In production, we would:
- Optimize limit order fill rates
- Use post-only orders when possible
- Monitor execution quality closely

### Interview Q&A

**Q: Have you accounted for transaction costs?**

> A: Partially. Current backtest assumes no fees/slippage, which is optimistic. Live trading faces real costs. The 15bps price tolerance in our matcher partially captures this variance.
>
> For production, we would:
> - Add explicit fee modeling (0.02-0.04% per side)
> - Add slippage model based on order size vs volume
> - Backtest with pessimistic assumptions

---

## 8. CAVEATS & PRODUCTION READINESS

### Known Limitations

1. **Sample Data**: Using simulated price data, not real historical BTC prices
2. **Short Sample Period**: 24 hours insufficient for regime diversity
3. **No Transaction Costs**: Backtest doesn't model fees/slippage explicitly
4. **Testnet Execution**: Live trades on Binance Testnet, not real capital
5. **Single Symbol**: No portfolio diversification

### What Would Change for Production?

1. **Data Source**: Real tick data from multiple exchanges
2. **Backtest Window**: 12+ months with walk-forward validation
3. **Transaction Costs**: Explicit fee and slippage modeling
4. **Risk Limits**: Position limits, drawdown circuit breakers
5. **Monitoring**: Real-time alerts for parity violations
6. **Redundancy**: Multiple data feeds, failover execution
7. **Compliance**: Regulation consideration, audit trails

### Interview Q&A

**Q: Is this system ready for real money?**

> A: **No.** This is a technically sound prototype demonstrating execution parity and professional engineering practices. For real capital deployment, we would need:
> - 10X more backtesting
> - Out-of-sample validation
> - Live paper trading for 30+ days
> - Risk committee review
> - Regulatory compliance
> - Client suitability assessment
>
> The system architecture is production-grade, but the strategy edge requires extensive validation.

---

## 9. KEY TAKEAWAYS FOR INTERVIEW

### What Demonstrates Professional Standards

✅ **Same strategy class in backtest and live** → Execution parity guarantee  
✅ **Timestamp-based trade matching** → Correct parity validation methodology  
✅ **Equity curve Sharpe Ratio** → Institutional-grade metric calculation  
✅ **Comprehensive diagnostics** → JSON exports, detailed logging, mismatch categorization  
✅ **Regime classification** → Post-hoc analysis without overfitting  
✅ **Honest limitation disclosure** → Understanding sample size, costs, production requirements  

### Questions You Should Ask Back

1. "What's your typical requirement for minimum trade count in strategy validation?"
2. "Do you use walk-forward analysis or fixed-period backtesting?"
3. "How do you handle regime shifts in live trading when backtest shows strong alpha?"
4. "What's your process for strategy decommissioning if live performance degrades?"

### Red Flags to Avoid

❌ Claiming statistical significance with <100 trades  
❌ Ignoring transaction costs  
❌ Using per-trade Sharpe instead of equity curve Sharpe  
❌ Index-based parity matching  
❌ Overfitting to single regime  

---

## 10. SYSTEM ARCHITECTURE DIAGRAM

```
┌─────────────────────────────────────────────────────────┐
│                   STRATEGY (Shared)                     │
│          MultiTimeframeStrategy.generate_signal()       │
│                                                          │
│  • 15m + 1h alignment                                   │
│  • EMA200, RSI14, ATR14 calculations                    │
│  • Regime classification                                │
│  • Entry/exit logic (deterministic)                     │
└────────────────┬──────────────────────┬─────────────────┘
                 │                      │
        ┌────────▼────────┐    ┌───────▼────────┐
        │   BACKTEST      │    │   LIVE EXEC    │
        │                 │    │                │
        │  • Historical   │    │  • Binance API │
        │    data loop    │    │  • 10s polling │
        │  • Closed bars  │    │  • Real orders │
        │  • SL/TP check  │    │  • Net latency │
        └────────┬────────┘    └───────┬────────┘
                 │                      │
                 ▼                      ▼
        backtest_trades.csv    live_trades.csv
                 │                      │
                 └──────────┬───────────┘
                            │
                    ┌───────▼────────┐
                    │  MATCHER       │
                    │                │
                    │  • Timestamp   │
                    │    matching    │
                    │  • ±15min tol  │
                    │  • 15bps price │
                    │  • Partial     │
                    │    classify    │
                    └───────┬────────┘
                            │
                ┌───────────┴──────────┐
                ▼                      ▼
        parity_report.txt   parity_diagnostics.json
```

---

## FINAL WORD

**This system demonstrates professional quant engineering:**

1. Correctness through shared code paths
2. Validation through timestamp-based matching
3. Metrics calculated per institutional standards
4. Honest assessment of limitations
5. Production-aware architecture

**It is NOT production-ready** due to sample size and validation requirements, but the **methodology is sound and defensible** at any professional interview.
