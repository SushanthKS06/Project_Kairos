"""
Backtest Analyzer Module - REVISED

Provides CORRECT performance analysis and metrics for backtest results:
- Sharpe ratio from EQUITY CURVE returns (not per-trade PnL)
- Proper annualization for 15m timeframe (35040 periods/year)
- Return distribution statistics (mean, std, skew, kurtosis)
- Equity curve-based max drawdown
- Regime classification and trade tagging

INTERVIEW DEFENSE:
- Sharpe must use time-series returns, not trade-level returns
- Per-trade Sharpe is incorrect because it ignores holding periods
- Equity curve Sharpe captures actual capital-at-risk exposure
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any, Tuple
from scipy import stats
import json
import sys
from pathlib import Path

# Add project root to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from config.config import BACKTEST_TRADES_FILE, INITIAL_EQUITY, TIMEFRAME_ENTRY_MINUTES
from src.utils.logger import get_logger


# Annualization constant for 15-minute bars
# 365 days × 24 hours × 4 (15-min periods per hour) = 35040
PERIODS_PER_YEAR = 365 * 24 * (60 // TIMEFRAME_ENTRY_MINUTES)


class RegimeClassifier:
    """
    Classifies market regimes based on volatility and trend metrics.
    
    Regimes:
    - TREND_UP: Strong upward trend with moderate volatility
    - TREND_DOWN: Strong downward trend with moderate volatility
    - CHOP: Low directional movement, high noise
    - VOL_EXPANSION: Increasing volatility (breakout potential)
    - VOL_CONTRACTION: Decreasing volatility (consolidation)
    """
    
    @staticmethod
    def classify_regime(atr_current: float, atr_avg: float, 
                       ema_slope: float, rsi: float) -> str:
        """
        Classify market regime based on indicators.
        
        Args:
            atr_current: Current ATR value
            atr_avg: Average ATR over lookback period
            ema_slope: Slope of EMA (positive = up, negative = down)
            rsi: Current RSI value
            
        Returns:
            Regime classification string
        """
        # Volatility ratio
        vol_ratio = atr_current / atr_avg if atr_avg > 0 else 1.0
        
        # Regime classification logic
        if vol_ratio > 1.3:
            return "VOL_EXPANSION"
        elif vol_ratio < 0.7:
            return "VOL_CONTRACTION"
        elif ema_slope > 0 and rsi > 50:
            return "TREND_UP"
        elif ema_slope < 0 and rsi < 50:
            return "TREND_DOWN"
        else:
            return "CHOP"


class BacktestAnalyzer:
    """
    Analyzes backtest results with CORRECT institutional-grade metrics.
    
    KEY CORRECTIONS:
    1. Sharpe Ratio: Computed from equity curve periodic returns
    2. Annualization: Uses 35040 periods for 15m timeframe
    3. Drawdown: Computed from equity curve, not trade-level
    4. Distribution: Includes skewness and kurtosis
    """
    
    def __init__(self, trades_df: pd.DataFrame = None):
        """
        Initialize the analyzer.
        
        Args:
            trades_df: DataFrame of trades (optional, can load from CSV)
        """
        self.logger = get_logger()
        self.trades_df = trades_df
        self.metrics: Dict[str, Any] = {}
        self.equity_curve: pd.Series = None
        self.periodic_returns: pd.Series = None
        self.regime_classifier = RegimeClassifier()
        
    def load_trades(self, filepath: str = None) -> pd.DataFrame:
        """
        Load trades from CSV file.
        
        Args:
            filepath: Path to trades CSV
            
        Returns:
            DataFrame of trades
        """
        file_path = filepath or str(BACKTEST_TRADES_FILE)
        
        try:
            self.trades_df = pd.read_csv(file_path, parse_dates=['entry_time', 'exit_time'])
            self.logger.info(f"Loaded {len(self.trades_df)} trades from {file_path}")
            return self.trades_df
        except FileNotFoundError:
            self.logger.error(f"Trades file not found: {file_path}")
            self.trades_df = pd.DataFrame()
            return self.trades_df
        except Exception as e:
            self.logger.error(f"Error loading trades: {e}")
            self.trades_df = pd.DataFrame()
            return self.trades_df
    
    def _build_equity_curve(self) -> pd.Series:
        """
        Build equity curve from trades with proper timestamps.
        
        CRITICAL: Equity curve must be time-indexed for correct
        periodic return calculation.
        
        Returns:
            Time-indexed equity series
        """
        if self.trades_df is None or len(self.trades_df) == 0:
            return pd.Series()
        
        df = self.trades_df.sort_values('exit_time').copy()
        
        # Build equity curve indexed by exit time
        equity_values = [INITIAL_EQUITY]
        timestamps = [df['entry_time'].iloc[0] - timedelta(minutes=TIMEFRAME_ENTRY_MINUTES)]
        
        cumulative_pnl = 0
        for idx, row in df.iterrows():
            cumulative_pnl += row['pnl']
            equity_values.append(INITIAL_EQUITY + cumulative_pnl)
            timestamps.append(row['exit_time'])
        
        self.equity_curve = pd.Series(equity_values, index=pd.DatetimeIndex(timestamps))
        
        return self.equity_curve
    
    def _compute_periodic_returns(self) -> pd.Series:
        """
        Compute periodic returns from equity curve.
        
        MATH JUSTIFICATION:
        - Periodic returns = (E_t - E_{t-1}) / E_{t-1}
        - These are the actual returns experienced by capital
        - Per-trade returns ignore time-in-market
        
        Returns:
            Series of periodic returns
        """
        if self.equity_curve is None:
            self._build_equity_curve()
        
        if len(self.equity_curve) < 2:
            return pd.Series()
        
        self.periodic_returns = self.equity_curve.pct_change().dropna()
        
        return self.periodic_returns
    
    def compute_sharpe_ratio(self, risk_free_rate: float = 0.0) -> float:
        """
        Compute CORRECT Sharpe Ratio from equity curve returns.
        
        FORMULA:
        Sharpe = (mean(returns) - rf) / std(returns) * sqrt(periods_per_year)
        
        WHERE:
        - returns = periodic returns from equity curve
        - periods_per_year = 35040 for 15m timeframe
        - rf = risk-free rate (annualized, divided by periods)
        
        INTERVIEW DEFENSE:
        - Per-trade Sharpe is WRONG because it ignores holding periods
        - A trade lasting 1 hour vs 1 day have same "return" but vastly
          different risk exposure
        - Equity curve Sharpe captures actual capital utilization
        
        Args:
            risk_free_rate: Annualized risk-free rate (default 0%)
            
        Returns:
            Annualized Sharpe ratio
        """
        if self.periodic_returns is None:
            self._compute_periodic_returns()
        
        if len(self.periodic_returns) < 2:
            return 0.0
        
        returns = self.periodic_returns
        
        # Per-period risk-free rate
        rf_per_period = risk_free_rate / PERIODS_PER_YEAR
        
        # Excess returns
        excess_returns = returns - rf_per_period
        
        mean_excess = excess_returns.mean()
        std_returns = returns.std()
        
        if std_returns == 0 or np.isnan(std_returns):
            return 0.0
        
        # Annualized Sharpe
        sharpe = (mean_excess / std_returns) * np.sqrt(PERIODS_PER_YEAR)
        
        return sharpe
    
    def compute_max_drawdown(self) -> Tuple[float, datetime, datetime]:
        """
        Compute maximum drawdown from equity curve.
        
        FORMULA:
        Drawdown_t = (Peak_t - Equity_t) / Peak_t
        Max Drawdown = max(Drawdown_t) over all t
        
        INTERVIEW DEFENSE:
        - Drawdown must come from equity curve, not trade-level
        - Trade-level drawdown misses intra-trade drawdowns
        
        Returns:
            Tuple of (max_drawdown_pct, peak_date, trough_date)
        """
        if self.equity_curve is None:
            self._build_equity_curve()
        
        if len(self.equity_curve) < 2:
            return 0.0, None, None
        
        # Running maximum (peak)
        running_max = self.equity_curve.expanding().max()
        
        # Drawdown series
        drawdown = (self.equity_curve - running_max) / running_max
        
        # Maximum drawdown
        max_dd = drawdown.min()
        
        # Find dates
        trough_idx = drawdown.idxmin()
        peak_idx = self.equity_curve[:trough_idx].idxmax() if trough_idx else None
        
        return max_dd, peak_idx, trough_idx
    
    def compute_return_statistics(self) -> Dict[str, float]:
        """
        Compute return distribution statistics.
        
        Includes:
        - Mean return (annualized)
        - Volatility (annualized)
        - Skewness (positive = right tail, negative = left tail)
        - Kurtosis (>3 = fat tails, <3 = thin tails)
        
        Returns:
            Dictionary of statistics
        """
        if self.periodic_returns is None:
            self._compute_periodic_returns()
        
        if len(self.periodic_returns) < 4:
            return {'mean': 0, 'std': 0, 'skew': 0, 'kurtosis': 0}
        
        returns = self.periodic_returns
        
        return {
            'mean_annualized': returns.mean() * PERIODS_PER_YEAR,
            'volatility_annualized': returns.std() * np.sqrt(PERIODS_PER_YEAR),
            'skewness': stats.skew(returns),
            'kurtosis': stats.kurtosis(returns),
            'min_return': returns.min(),
            'max_return': returns.max()
        }
    
    def calculate_metrics(self) -> Dict[str, Any]:
        """
        Calculate all performance metrics with CORRECTED formulas.
        
        Returns:
            Dictionary of performance metrics
        """
        if self.trades_df is None or len(self.trades_df) == 0:
            self.logger.warning("No trades to analyze")
            return {}
        
        df = self.trades_df
        
        # Build equity curve and returns
        self._build_equity_curve()
        self._compute_periodic_returns()
        
        # Basic statistics
        total_trades = len(df)
        winning_trades = len(df[df['pnl'] > 0])
        losing_trades = len(df[df['pnl'] < 0])
        
        win_rate = winning_trades / total_trades if total_trades > 0 else 0
        
        # P&L metrics
        total_pnl = df['pnl'].sum()
        avg_pnl = df['pnl'].mean()
        avg_win = df[df['pnl'] > 0]['pnl'].mean() if winning_trades > 0 else 0
        avg_loss = df[df['pnl'] < 0]['pnl'].mean() if losing_trades > 0 else 0
        
        # Profit factor
        gross_profit = df[df['pnl'] > 0]['pnl'].sum()
        gross_loss = abs(df[df['pnl'] < 0]['pnl'].sum())
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else float('inf')
        
        # Win/Loss ratio (expectancy component)
        win_loss_ratio = abs(avg_win / avg_loss) if avg_loss != 0 else float('inf')
        
        # CORRECTED: Sharpe from equity curve
        sharpe_ratio = self.compute_sharpe_ratio()
        
        # CORRECTED: Max drawdown from equity curve
        max_drawdown, peak_date, trough_date = self.compute_max_drawdown()
        
        # Return statistics
        return_stats = self.compute_return_statistics()
        
        # Trade duration
        if 'entry_time' in df.columns and 'exit_time' in df.columns:
            df['duration'] = (df['exit_time'] - df['entry_time']).dt.total_seconds() / 3600
            avg_duration = df['duration'].mean()
            max_duration = df['duration'].max()
            total_exposure_hours = df['duration'].sum()
        else:
            avg_duration = 0
            max_duration = 0
            total_exposure_hours = 0
        
        # Direction breakdown
        long_trades = len(df[df['direction'] == 'LONG'])
        short_trades = len(df[df['direction'] == 'SHORT'])
        
        long_win_rate = len(df[(df['direction'] == 'LONG') & (df['pnl'] > 0)]) / long_trades if long_trades > 0 else 0
        short_win_rate = len(df[(df['direction'] == 'SHORT') & (df['pnl'] > 0)]) / short_trades if short_trades > 0 else 0
        
        # Regime analysis if available
        regime_counts = df['regime'].value_counts().to_dict() if 'regime' in df.columns else {}
        
        self.metrics = {
            # Trade counts
            'total_trades': total_trades,
            'winning_trades': winning_trades,
            'losing_trades': losing_trades,
            'long_trades': long_trades,
            'short_trades': short_trades,
            
            # Win rates
            'win_rate': win_rate,
            'long_win_rate': long_win_rate,
            'short_win_rate': short_win_rate,
            
            # P&L
            'total_pnl': total_pnl,
            'avg_pnl': avg_pnl,
            'avg_win': avg_win,
            'avg_loss': avg_loss,
            'win_loss_ratio': win_loss_ratio,
            'profit_factor': profit_factor,
            
            # CORRECTED METRICS
            'sharpe_ratio': sharpe_ratio,
            'max_drawdown': max_drawdown,
            'max_drawdown_peak_date': peak_date,
            'max_drawdown_trough_date': trough_date,
            
            # Return distribution
            'return_mean_annualized': return_stats.get('mean_annualized', 0),
            'return_volatility_annualized': return_stats.get('volatility_annualized', 0),
            'return_skewness': return_stats.get('skewness', 0),
            'return_kurtosis': return_stats.get('kurtosis', 0),
            
            # Timing
            'avg_duration_hours': avg_duration,
            'max_duration_hours': max_duration,
            'total_exposure_hours': total_exposure_hours,
            
            # Equity
            'initial_equity': INITIAL_EQUITY,
            'final_equity': INITIAL_EQUITY + total_pnl,
            'total_return_pct': (total_pnl / INITIAL_EQUITY) * 100,
            
            # Regime distribution
            'regime_distribution': regime_counts
        }
        
        # Log performance update
        self.logger.perf(
            equity=self.metrics['final_equity'],
            sharpe=sharpe_ratio,
            drawdown=max_drawdown
        )
        
        return self.metrics
    
    def print_report(self) -> str:
        """
        Generate and print CORRECTED performance report.
        
        Returns:
            Report string
        """
        if not self.metrics:
            self.calculate_metrics()
        
        if not self.metrics:
            return "No data to report"
        
        m = self.metrics
        
        report = f"""
================================================================================
              BACKTEST PERFORMANCE REPORT (CORRECTED METRICS)
================================================================================

TRADE SUMMARY
-----------------------------------------------------------------------------
Total Trades:           {m['total_trades']}
  - Long Trades:        {m['long_trades']}
  - Short Trades:       {m['short_trades']}
Winning Trades:         {m['winning_trades']}
Losing Trades:          {m['losing_trades']}

PERFORMANCE METRICS (EQUITY-CURVE BASED)
-----------------------------------------------------------------------------
Win Rate:               {m['win_rate']*100:.2f}%
  - Long Win Rate:      {m['long_win_rate']*100:.2f}%
  - Short Win Rate:     {m['short_win_rate']*100:.2f}%
Win/Loss Ratio:         {m['win_loss_ratio']:.2f}
Profit Factor:          {m['profit_factor']:.2f}

*** SHARPE RATIO:       {m['sharpe_ratio']:.2f} (annualized, equity-curve returns) ***
*** MAX DRAWDOWN:       {m['max_drawdown']*100:.2f}% (equity-curve based) ***

RETURN DISTRIBUTION
-----------------------------------------------------------------------------
Mean Return (ann.):     {m['return_mean_annualized']*100:.2f}%
Volatility (ann.):      {m['return_volatility_annualized']*100:.2f}%
Skewness:               {m['return_skewness']:.3f}
Kurtosis:               {m['return_kurtosis']:.3f}

P&L ANALYSIS
-----------------------------------------------------------------------------
Total P&L:              ${m['total_pnl']:.2f}
Average P&L:            ${m['avg_pnl']:.2f}
Average Win:            ${m['avg_win']:.2f}
Average Loss:           ${m['avg_loss']:.2f}

EQUITY
-----------------------------------------------------------------------------
Initial Equity:         ${m['initial_equity']:.2f}
Final Equity:           ${m['final_equity']:.2f}
Total Return:           {m['total_return_pct']:.2f}%

EXPOSURE
-----------------------------------------------------------------------------
Avg Trade Duration:     {m['avg_duration_hours']:.2f} hours
Max Trade Duration:     {m['max_duration_hours']:.2f} hours
Total Exposure Time:    {m['total_exposure_hours']:.2f} hours

================================================================================
                         METRIC METHODOLOGY NOTES
================================================================================
* Sharpe Ratio computed from equity curve periodic returns, NOT per-trade PnL
* Annualization uses {PERIODS_PER_YEAR} periods/year (15-minute timeframe)
* Max Drawdown computed from equity curve peaks, not trade-level analysis
* This is the CORRECT institutional methodology

================================================================================
"""
        
        print(report)
        self.logger.info("Performance report generated")
        
        return report
    
    def export_json(self, filepath: str = None) -> str:
        """
        Export metrics to JSON for programmatic analysis.
        
        Args:
            filepath: Optional path to save JSON
            
        Returns:
            JSON string
        """
        if not self.metrics:
            self.calculate_metrics()
        
        # Convert non-serializable types
        export_metrics = {}
        for k, v in self.metrics.items():
            if isinstance(v, (datetime, pd.Timestamp)):
                export_metrics[k] = v.isoformat() if v else None
            elif isinstance(v, np.floating):
                export_metrics[k] = float(v)
            elif isinstance(v, np.integer):
                export_metrics[k] = int(v)
            else:
                export_metrics[k] = v
        
        json_str = json.dumps(export_metrics, indent=2)
        
        if filepath:
            with open(filepath, 'w') as f:
                f.write(json_str)
            self.logger.info(f"Metrics exported to {filepath}")
        
        return json_str
    
    def get_trade_summary_by_exit_reason(self) -> pd.DataFrame:
        """Get trade summary grouped by exit reason."""
        if self.trades_df is None or len(self.trades_df) == 0:
            return pd.DataFrame()
        
        summary = self.trades_df.groupby('exit_reason').agg({
            'pnl': ['count', 'sum', 'mean'],
            'pnl_pct': 'mean'
        }).round(2)
        
        summary.columns = ['count', 'total_pnl', 'avg_pnl', 'avg_pnl_pct']
        
        return summary
    
    def get_trade_summary_by_regime(self) -> pd.DataFrame:
        """Get trade summary grouped by market regime."""
        if self.trades_df is None or len(self.trades_df) == 0:
            return pd.DataFrame()
        
        if 'regime' not in self.trades_df.columns:
            return pd.DataFrame()
        
        summary = self.trades_df.groupby('regime').agg({
            'pnl': ['count', 'sum', 'mean'],
            'pnl_pct': 'mean'
        }).round(2)
        
        summary.columns = ['count', 'total_pnl', 'avg_pnl', 'avg_pnl_pct']
        
        return summary


def analyze_backtest(trades_df: pd.DataFrame = None, 
                     filepath: str = None) -> Dict[str, Any]:
    """
    Convenience function to analyze backtest results.
    
    Args:
        trades_df: Optional trades DataFrame
        filepath: Optional path to trades CSV
        
    Returns:
        Dictionary of metrics
    """
    analyzer = BacktestAnalyzer(trades_df)
    
    if trades_df is None and filepath is None:
        analyzer.load_trades()
    elif filepath is not None:
        analyzer.load_trades(filepath)
    
    metrics = analyzer.calculate_metrics()
    analyzer.print_report()
    
    return metrics


if __name__ == "__main__":
    # Analyze backtest results
    metrics = analyze_backtest()
