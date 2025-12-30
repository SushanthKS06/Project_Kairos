"""
Backtest Runner Module - ENHANCED

Executes backtests using the shared Strategy class with:
- Precomputed indicators
- Regime classification and tagging
- Trade quality tracking

Ensures identical signal generation to live trading.
"""

import pandas as pd
import numpy as np
from datetime import datetime
from typing import List, Dict, Optional, Any
import sys
from pathlib import Path

# Add project root to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from config.config import (
    SYMBOL, BACKTEST_TRADES_FILE, INITIAL_EQUITY,
    BACKTEST_START_DATE, BACKTEST_END_DATE
)
from src.strategy.base import Signal, SignalType, Position
from src.strategy.multi_tf import MultiTimeframeStrategy
from src.utils.data import DataManager
from src.utils.logger import get_logger


class BacktestRunner:
    """
    Executes backtests with the multi-timeframe strategy.
    
    ENHANCEMENTS:
    - Regime tagging for each trade
    - Track trade quality metrics
    - Export trades with regime classification
    """
    
    def __init__(self):
        """Initialize the backtest runner."""
        self.logger = get_logger()
        self.strategy = MultiTimeframeStrategy()
        self.data_manager = DataManager()
        
        # State tracking
        self.equity = INITIAL_EQUITY
        self.trades: List[Dict[str, Any]] = []
        self.current_position: Optional[Position] = None
        self.trade_counter = 0
        self.current_regime: str = "UNKNOWN"
        
    def run(self, df_15m: pd.DataFrame = None, 
            df_1h: pd.DataFrame = None) -> List[Dict[str, Any]]:
        """
        Run backtest on provided or generated data.
        
        Args:
            df_15m: 15-minute OHLCV data (optional, generates sample if None)
            df_1h: 1-hour OHLCV data (optional, generates sample if None)
            
        Returns:
            List of trade records with regime tags
        """
        self.logger.info("=" * 60)
        self.logger.info("STARTING BACKTEST (ENHANCED)")
        self.logger.info("=" * 60)
        
        # Generate sample data if not provided
        if df_15m is None or df_1h is None:
            self.logger.info("Generating sample data for backtest...")
            df_15m, df_1h = self.data_manager.generate_sample_data(num_15m_candles=2000)
        
        # Prepare data with indicators and alignment
        self.logger.info("Preparing data with indicators...")
        prepared_data = self.data_manager.prepare_backtest_data(df_15m, df_1h)
        
        self.logger.info(f"Backtesting {len(prepared_data)} candles")
        self.logger.info(f"Date range: {prepared_data['timestamp'].iloc[0]} to "
                        f"{prepared_data['timestamp'].iloc[-1]}")
        self.logger.info(f"Initial equity: ${self.equity:.2f}")
        self.logger.info("-" * 60)
        
        # Reset state
        self.trades = []
        self.current_position = None
        self.trade_counter = 0
        self.equity = INITIAL_EQUITY
        
        # Reset strategy's ATR buffer for clean start
        self.strategy.atr_buffer = []
        
        # Iterate through each closed 15m candle
        for idx, row in prepared_data.iterrows():
            self._process_bar(row)
        
        # Close any remaining position at end
        if self.current_position is not None:
            last_row = prepared_data.iloc[-1]
            self._close_position(last_row, "BACKTEST_END")
        
        # Save trades to CSV
        self._save_trades()
        
        # Log summary
        self.logger.info("=" * 60)
        self.logger.info("BACKTEST COMPLETE")
        self.logger.info(f"Total trades: {len(self.trades)}")
        self.logger.info(f"Final equity: ${self.equity:.2f}")
        self.logger.info(f"Return: {((self.equity / INITIAL_EQUITY) - 1) * 100:.2f}%")
        
        # Regime distribution
        if self.trades:
            regime_counts = pd.DataFrame(self.trades)['regime'].value_counts()
            self.logger.info(f"Regime distribution: {regime_counts.to_dict()}")
        
        self.logger.info("=" * 60)
        
        return self.trades
    
    def _process_bar(self, bar: pd.Series) -> None:
        """
        Process a single bar and generate/execute signals.
        
        Args:
            bar: Current candle with indicators
        """
        close = bar['close']
        timestamp = bar['timestamp']
        
        # Check exit conditions for existing position first
        if self.current_position is not None:
            should_exit, exit_reason = self.current_position.check_exit_conditions(close)
            if should_exit:
                self._close_position(bar, exit_reason)
                return
        
        # Generate signal from strategy (includes regime classification)
        signal = self.strategy.generate_signal(bar, self.current_position)
        
        # Store current regime from signal
        self.current_regime = signal.metadata.get('regime', 'UNKNOWN')
        
        # Execute signal
        if signal.signal_type == SignalType.LONG and self.current_position is None:
            self._open_position(bar, "LONG", signal)
            
        elif signal.signal_type == SignalType.SHORT and self.current_position is None:
            self._open_position(bar, "SHORT", signal)
            
        elif signal.signal_type == SignalType.CLOSE and self.current_position is not None:
            exit_reason = signal.metadata.get('exit_reason', 'SIGNAL')
            self._close_position(bar, exit_reason)
    
    def _open_position(self, bar: pd.Series, direction: str, signal: Signal) -> None:
        """
        Open a new position with regime tagging.
        
        Args:
            bar: Current bar data
            direction: "LONG" or "SHORT"
            signal: Signal that triggered the entry
        """
        entry_price = bar['close']
        atr = bar['atr']
        timestamp = bar['timestamp']
        regime = signal.metadata.get('regime', 'UNKNOWN')
        
        # Compute position size
        position_size = self.strategy.compute_position_size(self.equity, atr)
        
        # Get volatility-adjusted exit levels
        tp, sl = self.strategy.get_exit_levels(entry_price, atr, direction, regime)
        
        # Create position with regime metadata
        self.current_position = Position(
            direction=direction,
            entry_price=entry_price,
            entry_time=timestamp,
            quantity=position_size,
            stop_loss=sl,
            take_profit=tp,
            metadata={
                'atr': atr, 
                'signal': signal.justification,
                'regime': regime
            }
        )
        
        self.logger.order_submit("MARKET", direction, entry_price, position_size)
        self.logger.order_fill(entry_price, position_size, sl, tp)
    
    def _close_position(self, bar: pd.Series, exit_reason: str) -> None:
        """
        Close the current position and record the trade with regime tag.
        
        Args:
            bar: Current bar data
            exit_reason: Reason for closing
        """
        if self.current_position is None:
            return
        
        exit_price = bar['close']
        timestamp = bar['timestamp']
        position = self.current_position
        
        # Get regime from position metadata
        regime = position.metadata.get('regime', self.current_regime)
        
        # Calculate P&L
        if position.direction == "LONG":
            pnl = (exit_price - position.entry_price) * position.quantity
        else:  # SHORT
            pnl = (position.entry_price - exit_price) * position.quantity
        
        pnl_pct = (pnl / (position.entry_price * position.quantity)) * 100
        
        # Update equity
        self.equity += pnl
        
        self.trade_counter += 1
        
        # Record trade with regime tag
        trade_record = {
            'trade_id': self.trade_counter,
            'direction': position.direction,
            'entry_time': position.entry_time,
            'entry_price': position.entry_price,
            'exit_time': timestamp,
            'exit_price': exit_price,
            'quantity': position.quantity,
            'stop_loss': position.stop_loss,
            'take_profit': position.take_profit,
            'pnl': pnl,
            'pnl_pct': pnl_pct,
            'exit_reason': exit_reason,
            'equity_after': self.equity,
            'regime': regime  # NEW: Regime tag
        }
        
        self.trades.append(trade_record)
        
        self.logger.exit(exit_reason, position.entry_price, exit_price, pnl, pnl_pct)
        self.logger.trade_summary(trade_record)
        
        # Clear position
        self.current_position = None
    
    def _save_trades(self) -> None:
        """Save trades to CSV file with regime column."""
        if not self.trades:
            self.logger.warning("No trades to save")
            return
        
        df = pd.DataFrame(self.trades)
        df.to_csv(BACKTEST_TRADES_FILE, index=False)
        self.logger.info(f"Saved {len(self.trades)} trades to {BACKTEST_TRADES_FILE}")
    
    def get_trades_df(self) -> pd.DataFrame:
        """Get trades as DataFrame."""
        return pd.DataFrame(self.trades)


def run_backtest(df_15m: pd.DataFrame = None, 
                 df_1h: pd.DataFrame = None) -> List[Dict[str, Any]]:
    """
    Convenience function to run backtest.
    
    Args:
        df_15m: Optional 15m data
        df_1h: Optional 1h data
        
    Returns:
        List of trade records
    """
    runner = BacktestRunner()
    return runner.run(df_15m, df_1h)


if __name__ == "__main__":
    import argparse
    from pathlib import Path
    
    parser = argparse.ArgumentParser(
        description="Backtest multi-timeframe trading strategy"
    )
    parser.add_argument(
        '--start',
        type=str,
        default=None,
        help='Start date (YYYY-MM-DD) for backtest window'
    )
    parser.add_argument(
        '--end',
        type=str,
        default=None,
        help='End date (YYYY-MM-DD) for backtest window'
    )
    parser.add_argument(
        '--live-window',
        action='store_true',
        help='Auto-detect live trading window from live_trades.csv'
    )
    parser.add_argument(
        '--sample',
        action='store_true',
        help='Force use of sample data instead of historical'
    )
    
    args = parser.parse_args()
    
    # Initialize
    data_manager = DataManager()
    logger = get_logger()
    
    # Import historical data fetcher
    from config.config import DATA_DIR, LIVE_TRADES_FILE
    HISTORY_DIR = DATA_DIR / "history"
    
    # Determine date range
    start_date = None
    end_date = None
    use_historical = False
    
    if args.live_window:
        # Auto-detect from live trades file
        try:
            live_trades = pd.read_csv(LIVE_TRADES_FILE, parse_dates=['entry_time', 'exit_time'])
            if len(live_trades) > 0:
                start_date = live_trades['entry_time'].min().strftime('%Y-%m-%d')
                end_date = live_trades['exit_time'].max().strftime('%Y-%m-%d')
                logger.info(f"Detected live window: {start_date} to {end_date}")
                use_historical = True
            else:
                logger.warning("No live trades found, using sample data")
        except Exception as e:
            logger.warning(f"Could not read live trades: {e}, using sample data")
    elif args.start and args.end:
        start_date = args.start
        end_date = args.end
        use_historical = True
    
    # Load data
    df_15m = None
    df_1h = None
    
    if use_historical and not args.sample:
        # Try to load historical data files
        file_15m = HISTORY_DIR / f"BTCUSDT_15m_{start_date}_{end_date}.csv"
        file_1h = HISTORY_DIR / f"BTCUSDT_1h_{start_date}_{end_date}.csv"
        
        if file_15m.exists() and file_1h.exists():
            logger.info(f"Loading historical data for {start_date} to {end_date}")
            df_15m = pd.read_csv(file_15m, parse_dates=['timestamp'])
            df_1h = pd.read_csv(file_1h, parse_dates=['timestamp'])
            logger.info(f"Loaded {len(df_15m)} 15m candles and {len(df_1h)} 1h candles")
        else:
            # Try to download automatically
            logger.info("Historical data not cached, attempting download...")
            try:
                from src.utils.historical_data import download_historical_data
                
                df_15m = download_historical_data('BTCUSDT', '15m', start_date, end_date)
                df_1h = download_historical_data('BTCUSDT', '1h', start_date, end_date)
                logger.info(f"Downloaded {len(df_15m)} 15m candles and {len(df_1h)} 1h candles")
            except Exception as e:
                logger.error(f"Failed to download historical data: {e}")
                logger.info("")
                logger.info("="*70)
                logger.info("[HINT] Download historical data manually:")
                logger.info(f"  python -m src.utils.historical_data BTCUSDT 15m {start_date} {end_date}")
                logger.info(f"  python -m src.utils.historical_data BTCUSDT 1h {start_date} {end_date}")
                logger.info("")
                logger.info("OR use sample data with --sample flag:")
                logger.info(f"  python -m src.backtesting.runner --sample")
                logger.info("="*70)
                sys.exit(1)
    
    if df_15m is None or df_1h is None:
        logger.info("Using sample data for backtest")
        df_15m, df_1h = data_manager.generate_sample_data(num_15m_candles=2000)
    
    # Run backtest
    runner = BacktestRunner()
    trades = runner.run(df_15m, df_1h)
    
    # Save with dated filename if using date range
    if use_historical and start_date and end_date:
        dated_filepath = DATA_DIR / f"backtest_trades_{start_date}_{end_date}.csv"
        
        # Define columns to ensure headers even with 0 trades
        backtest_columns = [
            'trade_id', 'direction', 'entry_time', 'entry_price',
            'exit_time', 'exit_price', 'quantity', 'stop_loss', 
            'take_profit', 'pnl', 'pnl_pct', 'exit_reason', 'regime'
        ]
        
        if len(trades) > 0:
            df = pd.DataFrame(trades)
        else:
            # Create empty DataFrame with proper columns
            df = pd.DataFrame(columns=backtest_columns)
        
        df.to_csv(dated_filepath, index=False)
        logger.info(f"Saved dated backtest to: {dated_filepath}")
    
    print(f"\nCompleted backtest with {len(trades)} trades")
