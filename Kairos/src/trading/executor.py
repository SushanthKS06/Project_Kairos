"""
Live Execution Module

Handles live trading execution on Binance Testnet:
- Polls OHLCV data every 10 seconds
- Detects closed candles
- Calls Strategy.generate_signal() for decisions
- Executes orders with limit-first, market-fallback logic

SESSION MANAGEMENT:
- Archives previous session's live_trades.csv before starting
- Creates fresh CSV for each session
- Always writes CSV (even if empty with headers only)
"""

import time
import os
import shutil
import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Optional, Dict, List, Any
import sys
from pathlib import Path

# Add project root to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from config.config import (
    SYMBOL, TIMEFRAME_ENTRY, TIMEFRAME_CONFIRMATION,
    TIMEFRAME_ENTRY_MINUTES, TIMEFRAME_CONFIRMATION_MINUTES,
    POLL_INTERVAL_SECONDS, LIMIT_ORDER_TIMEOUT_SECONDS,
    INITIAL_EQUITY, LIVE_TRADES_FILE, WARMUP_CANDLES, DATA_DIR
)
from src.strategy.base import Signal, SignalType, Position
from src.strategy.multi_tf import MultiTimeframeStrategy
from src.trading.exchange import BinanceExchange
from src.utils.data import DataManager
from src.utils.logger import get_logger


# Archive directory for old session logs
ARCHIVE_DIR = DATA_DIR / "archive"

# CSV column headers for live trades
LIVE_TRADES_COLUMNS = [
    'trade_id', 'direction', 'entry_time', 'entry_price', 
    'exit_time', 'exit_price', 'quantity', 'stop_loss', 
    'take_profit', 'pnl', 'pnl_pct', 'exit_reason', 'regime'
]


class SessionManager:
    """
    Manages session-based trade log files.
    
    Responsibilities:
    - Archive old live_trades.csv before new session
    - Create fresh CSV for current session
    - Ensure clean separation between sessions
    
    PARITY PRESERVATION:
    - This is file I/O only, no impact on strategy logic
    - Deterministic: same session start = same archive name
    """
    
    def __init__(self):
        """Initialize session manager."""
        self.logger = get_logger()
        self.session_start_time = datetime.now()
        self.session_id = self.session_start_time.strftime("%Y%m%d_%H%M%S")
        
    def archive_previous_session(self) -> Optional[str]:
        """
        Archive the previous session's live trades file if it exists and is not empty.
        
        Returns:
            Path to archived file, or None if no archive was created
        """
        live_trades_path = Path(LIVE_TRADES_FILE)
        
        # Check if file exists
        if not live_trades_path.exists():
            self.logger.info("No previous live_trades.csv to archive")
            return None
        
        # Check if file is empty or header-only
        try:
            df = pd.read_csv(live_trades_path)
            if len(df) == 0:
                self.logger.info("Previous live_trades.csv is empty, deleting instead of archiving")
                live_trades_path.unlink()
                return None
        except pd.errors.EmptyDataError:
            self.logger.info("Previous live_trades.csv has no data, deleting")
            live_trades_path.unlink()
            return None
        except Exception as e:
            self.logger.warning(f"Could not read previous live_trades.csv: {e}")
            # Still try to archive it
        
        # Create archive directory if needed
        ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
        
        # Generate archive filename with timestamp from file modification time
        file_mtime = datetime.fromtimestamp(live_trades_path.stat().st_mtime)
        archive_name = f"live_trades_{file_mtime.strftime('%Y%m%d_%H%M')}.csv"
        archive_path = ARCHIVE_DIR / archive_name
        
        # Handle duplicate names by adding seconds
        if archive_path.exists():
            archive_name = f"live_trades_{file_mtime.strftime('%Y%m%d_%H%M%S')}.csv"
            archive_path = ARCHIVE_DIR / archive_name
        
        # Move file to archive
        try:
            shutil.move(str(live_trades_path), str(archive_path))
            self.logger.info(
                f"[ARCHIVE] old_log={live_trades_path} -> new_path={archive_path}"
            )
            return str(archive_path)
        except Exception as e:
            self.logger.error(f"Failed to archive live_trades.csv: {e}")
            return None
    
    def initialize_session_csv(self) -> None:
        """
        Create a new empty live_trades.csv with headers for the current session.
        """
        live_trades_path = Path(LIVE_TRADES_FILE)
        
        # Create empty DataFrame with headers
        df = pd.DataFrame(columns=LIVE_TRADES_COLUMNS)
        df.to_csv(live_trades_path, index=False)
        
        self.logger.info(
            f"[SESSION] created new live_trades.csv for session {self.session_id}"
        )
    
    def prepare_session(self) -> None:
        """
        Prepare for a new trading session:
        1. Archive previous session if exists
        2. Create fresh CSV for current session
        """
        self.archive_previous_session()
        self.initialize_session_csv()
    
    @staticmethod
    def list_archived_sessions() -> List[str]:
        """
        List all archived session files.
        
        Returns:
            List of archive filenames sorted by date (newest first)
        """
        if not ARCHIVE_DIR.exists():
            return []
        
        archives = list(ARCHIVE_DIR.glob("live_trades_*.csv"))
        # Sort by modification time, newest first
        archives.sort(key=lambda x: x.stat().st_mtime, reverse=True)
        return [str(a) for a in archives]
    
    @staticmethod
    def get_latest_archive() -> Optional[str]:
        """
        Get the most recent archived session file.
        
        Returns:
            Path to latest archive, or None if no archives exist
        """
        archives = SessionManager.list_archived_sessions()
        return archives[0] if archives else None


class LiveExecutor:
    """
    Live trading executor using Binance Testnet.
    
    Ensures parity with backtesting by:
    - Using same Strategy.generate_signal() method
    - Processing only fully closed candles
    - Precomputing indicators consistently
    
    SESSION MANAGEMENT:
    - Archives previous session's trades before starting
    - Creates fresh CSV for each session
    - Always saves CSV (even if zero trades)
    """
    
    def __init__(self):
        """Initialize the live executor."""
        self.logger = get_logger()
        self.exchange = BinanceExchange(testnet=True)
        self.strategy = MultiTimeframeStrategy()
        self.data_manager = DataManager(self.exchange)
        self.session_manager = SessionManager()
        
        # State tracking
        self.current_position: Optional[Position] = None
        self.trades: List[Dict[str, Any]] = []
        self.trade_counter = 0
        self.current_regime: str = "UNKNOWN"
        
        # Candle tracking
        self.last_15m_timestamp: Optional[datetime] = None
        self.last_1h_timestamp: Optional[datetime] = None
        
        # Data buffers
        self.buffer_15m: pd.DataFrame = pd.DataFrame()
        self.buffer_1h: pd.DataFrame = pd.DataFrame()
        
        self.running = False
        
    def warmup(self) -> bool:
        """
        Warm up with historical data for indicator computation.
        
        Returns:
            True if warmup successful
        """
        self.logger.info("Starting warmup with historical data...")
        
        try:
            # Fetch historical 15m data
            self.buffer_15m = self.exchange.fetch_ohlcv(
                SYMBOL, TIMEFRAME_ENTRY, limit=WARMUP_CANDLES
            )
            
            if len(self.buffer_15m) < WARMUP_CANDLES // 2:
                self.logger.error("Insufficient 15m data for warmup")
                return False
            
            # Fetch historical 1h data
            self.buffer_1h = self.exchange.fetch_ohlcv(
                SYMBOL, TIMEFRAME_CONFIRMATION, limit=WARMUP_CANDLES
            )
            
            if len(self.buffer_1h) < WARMUP_CANDLES // 4:
                self.logger.error("Insufficient 1h data for warmup")
                return False
            
            # Add indicators
            self.buffer_15m = self.data_manager.add_indicators(
                self.buffer_15m, TIMEFRAME_ENTRY
            )
            self.buffer_1h = self.data_manager.add_indicators(
                self.buffer_1h, TIMEFRAME_CONFIRMATION
            )
            
            # Set last candle timestamps
            self.last_15m_timestamp = self.buffer_15m['timestamp'].iloc[-1]
            self.last_1h_timestamp = self.buffer_1h['timestamp'].iloc[-1]
            
            self.logger.info(f"Warmup complete: {len(self.buffer_15m)} 15m candles, "
                           f"{len(self.buffer_1h)} 1h candles")
            self.logger.info(f"Last 15m: {self.last_15m_timestamp}")
            self.logger.info(f"Last 1h: {self.last_1h_timestamp}")
            
            return True
            
        except Exception as e:
            self.logger.error(f"Warmup failed: {e}")
            return False
    
    def _get_aligned_bar(self) -> Optional[pd.Series]:
        """
        Get the current bar with aligned 1h data.
        
        Returns:
            Series with aligned data or None
        """
        if len(self.buffer_15m) == 0 or len(self.buffer_1h) == 0:
            return None
        
        # Get latest 15m bar
        latest_15m = self.buffer_15m.iloc[-1].copy()
        
        # Find aligned 1h data
        ts_15m = latest_15m['timestamp']
        valid_1h = self.buffer_1h[self.buffer_1h['timestamp'] <= ts_15m]
        
        if len(valid_1h) == 0:
            return None
        
        latest_1h = valid_1h.iloc[-1]
        
        # Add 1h data to 15m bar
        latest_15m['ema200_1h'] = latest_1h['ema200']
        latest_15m['close_1h'] = latest_1h['close']
        
        return latest_15m
    
    def _update_buffers(self) -> bool:
        """
        Update data buffers with new candles.
        
        Returns:
            True if new 15m candle detected
        """
        new_15m = False
        
        try:
            # Fetch latest 15m data
            new_15m_data = self.exchange.fetch_ohlcv(SYMBOL, TIMEFRAME_ENTRY, limit=5)
            
            if len(new_15m_data) > 0:
                latest_ts = new_15m_data['timestamp'].iloc[-1]
                
                if self.last_15m_timestamp is None or latest_ts > self.last_15m_timestamp:
                    # New candle(s) detected
                    new_15m = True
                    
                    # Append new data
                    new_candles = new_15m_data[new_15m_data['timestamp'] > self.last_15m_timestamp] \
                        if self.last_15m_timestamp else new_15m_data
                    
                    if len(new_candles) > 0:
                        self.buffer_15m = pd.concat([self.buffer_15m, new_candles], ignore_index=True)
                        self.buffer_15m = self.buffer_15m.drop_duplicates(subset=['timestamp'], keep='last')
                        self.buffer_15m = self.buffer_15m.sort_values('timestamp').reset_index(drop=True)
                        
                        # Recalculate indicators
                        self.buffer_15m = self.data_manager.add_indicators(
                            self.buffer_15m, TIMEFRAME_ENTRY
                        )
                        
                        self.last_15m_timestamp = self.buffer_15m['timestamp'].iloc[-1]
                        self.logger.debug(f"Updated 15m buffer, latest: {self.last_15m_timestamp}")
            
            # Fetch latest 1h data
            new_1h_data = self.exchange.fetch_ohlcv(SYMBOL, TIMEFRAME_CONFIRMATION, limit=3)
            
            if len(new_1h_data) > 0:
                latest_ts = new_1h_data['timestamp'].iloc[-1]
                
                if self.last_1h_timestamp is None or latest_ts > self.last_1h_timestamp:
                    new_candles = new_1h_data[new_1h_data['timestamp'] > self.last_1h_timestamp] \
                        if self.last_1h_timestamp else new_1h_data
                    
                    if len(new_candles) > 0:
                        self.buffer_1h = pd.concat([self.buffer_1h, new_candles], ignore_index=True)
                        self.buffer_1h = self.buffer_1h.drop_duplicates(subset=['timestamp'], keep='last')
                        self.buffer_1h = self.buffer_1h.sort_values('timestamp').reset_index(drop=True)
                        
                        # Recalculate indicators
                        self.buffer_1h = self.data_manager.add_indicators(
                            self.buffer_1h, TIMEFRAME_CONFIRMATION
                        )
                        
                        self.last_1h_timestamp = self.buffer_1h['timestamp'].iloc[-1]
                        self.logger.debug(f"Updated 1h buffer, latest: {self.last_1h_timestamp}")
            
            return new_15m
            
        except Exception as e:
            self.logger.error(f"Error updating buffers: {e}")
            return False
    
    def _execute_entry(self, signal: Signal, direction: str) -> bool:
        """
        Execute entry order with limit-first, market-fallback logic.
        
        Args:
            signal: Entry signal
            direction: "LONG" or "SHORT"
            
        Returns:
            True if order filled
        """
        # Get current account equity
        free_balance, total_balance = self.exchange.get_balance('USDT')
        if free_balance <= 0:
            self.logger.warning("Insufficient balance for trade")
            return False
        
        # Calculate position size
        current_bar = self._get_aligned_bar()
        if current_bar is None:
            return False
        
        atr = current_bar['atr']
        regime = signal.metadata.get('regime', 'UNKNOWN')
        position_size = self.strategy.compute_position_size(free_balance, atr)
        
        # Get midpoint price
        midpoint = self.exchange.get_midpoint_price(SYMBOL)
        if midpoint <= 0:
            self.logger.error("Could not get midpoint price")
            return False
        
        # Determine order side
        side = 'buy' if direction == 'LONG' else 'sell'
        
        # Try limit order first
        self.logger.info(f"Placing limit {side} order: {position_size:.6f} @ {midpoint:.2f}")
        limit_order = self.exchange.place_limit_order(SYMBOL, side, position_size, midpoint)
        
        if 'error' in limit_order:
            self.logger.warning(f"Limit order failed: {limit_order['error']}")
            # Fall back to market order immediately
            market_order = self.exchange.place_market_order(SYMBOL, side, position_size)
            if 'error' in market_order:
                self.logger.error(f"Market order also failed: {market_order['error']}")
                return False
            filled_order = market_order
        else:
            # Wait for limit order fill
            order_id = limit_order.get('id')
            is_filled, order_info = self.exchange.wait_for_fill(
                order_id, SYMBOL, LIMIT_ORDER_TIMEOUT_SECONDS
            )
            
            if is_filled:
                filled_order = order_info
            else:
                # Cancel and replace with market
                self.logger.info("Limit order not filled, switching to market order")
                self.exchange.cancel_order(order_id, SYMBOL)
                
                market_order = self.exchange.place_market_order(SYMBOL, side, position_size)
                if 'error' in market_order:
                    self.logger.error(f"Market order failed: {market_order['error']}")
                    return False
                filled_order = market_order
        
        # Create position
        avg_price = filled_order.get('average', filled_order.get('price', midpoint))
        tp, sl = self.strategy.get_exit_levels(avg_price, atr, direction, regime)
        
        self.current_position = Position(
            direction=direction,
            entry_price=avg_price,
            entry_time=datetime.now(),
            quantity=position_size,
            stop_loss=sl,
            take_profit=tp,
            metadata={'order_id': filled_order.get('id'), 'atr': atr, 'regime': regime}
        )
        
        self.current_regime = regime
        self.logger.order_fill(avg_price, position_size, sl, tp, filled_order.get('id'))
        
        return True
    
    def _execute_exit(self, exit_reason: str) -> bool:
        """
        Execute exit order for current position.
        
        Args:
            exit_reason: Reason for exit
            
        Returns:
            True if exit successful
        """
        if self.current_position is None:
            return False
        
        position = self.current_position
        side = 'sell' if position.direction == 'LONG' else 'buy'
        regime = position.metadata.get('regime', self.current_regime)
        
        # Use market order for exits
        exit_order = self.exchange.place_market_order(SYMBOL, side, position.quantity)
        
        if 'error' in exit_order:
            self.logger.error(f"Exit order failed: {exit_order['error']}")
            return False
        
        exit_price = exit_order.get('average', exit_order.get('price', 0))
        
        # Calculate P&L
        if position.direction == 'LONG':
            pnl = (exit_price - position.entry_price) * position.quantity
        else:
            pnl = (position.entry_price - exit_price) * position.quantity
        
        pnl_pct = (pnl / (position.entry_price * position.quantity)) * 100
        
        self.trade_counter += 1
        
        # Record trade with regime
        trade_record = {
            'trade_id': self.trade_counter,
            'direction': position.direction,
            'entry_time': position.entry_time,
            'entry_price': position.entry_price,
            'exit_time': datetime.now(),
            'exit_price': exit_price,
            'quantity': position.quantity,
            'stop_loss': position.stop_loss,
            'take_profit': position.take_profit,
            'pnl': pnl,
            'pnl_pct': pnl_pct,
            'exit_reason': exit_reason,
            'regime': regime
        }
        
        self.trades.append(trade_record)
    
        # Save trade immediately to CSV (real-time logging)
        self._save_trades()
    
        self.logger.exit(exit_reason, position.entry_price, exit_price, pnl, pnl_pct)
        self.logger.trade_summary(trade_record)
        
        self.current_position = None
        
        return True
    
    def _process_signal(self, signal: Signal) -> None:
        """
        Process trading signal.
        
        Args:
            signal: Signal from strategy
        """
        if signal.signal_type == SignalType.LONG and self.current_position is None:
            self._execute_entry(signal, "LONG")
            
        elif signal.signal_type == SignalType.SHORT and self.current_position is None:
            self._execute_entry(signal, "SHORT")
            
        elif signal.signal_type == SignalType.CLOSE and self.current_position is not None:
            exit_reason = signal.metadata.get('exit_reason', 'SIGNAL')
            self._execute_exit(exit_reason)
    
    def _check_position_exits(self) -> None:
        """Check and execute any position exit conditions."""
        if self.current_position is None:
            return
        
        current_bar = self._get_aligned_bar()
        if current_bar is None:
            return
        
        current_price = current_bar['close']
        
        should_exit, exit_reason = self.current_position.check_exit_conditions(current_price)
        if should_exit:
            self._execute_exit(exit_reason)
    
    def run(self, max_iterations: int = None) -> List[Dict[str, Any]]:
        """
        Run the live trading loop.
        
        Args:
            max_iterations: Maximum number of iterations (None for infinite)
            
        Returns:
            List of completed trades
        """
        self.logger.info("=" * 60)
        self.logger.info("STARTING LIVE TRADING")
        self.logger.info("=" * 60)
        
        # Prepare session: archive old trades, create fresh CSV
        self.session_manager.prepare_session()
        
        # Warmup
        if not self.warmup():
            self.logger.error("Warmup failed, cannot start trading")
            return []
        
        self.running = True
        iteration = 0
        
        try:
            while self.running:
                if max_iterations and iteration >= max_iterations:
                    self.logger.info("Max iterations reached")
                    break
                
                iteration += 1
                
                # Update data buffers
                new_candle = self._update_buffers()
                
                # Check position exits
                self._check_position_exits()
                
                if new_candle:
                    # Get aligned bar data
                    current_bar = self._get_aligned_bar()
                    
                    if current_bar is not None and not current_bar.isna().any():
                        # Generate signal from strategy
                        signal = self.strategy.generate_signal(
                            current_bar, 
                            self.current_position
                        )
                        
                        # Store current regime
                        self.current_regime = signal.metadata.get('regime', 'UNKNOWN')
                        
                        # Process signal
                        self._process_signal(signal)
                
                # Sleep before next poll
                time.sleep(POLL_INTERVAL_SECONDS)
                
        except KeyboardInterrupt:
            self.logger.info("Received interrupt, stopping...")
        except Exception as e:
            self.logger.error(f"Error in trading loop: {e}")
        finally:
            self.running = False
            self._save_trades()
        
        self.logger.info("=" * 60)
        self.logger.info("LIVE TRADING STOPPED")
        self.logger.info(f"Total trades: {len(self.trades)}")
        self.logger.info("=" * 60)
        
        return self.trades
    
    def stop(self) -> None:
        """Stop the trading loop."""
        self.running = False
        self.logger.info("Stop signal received")
    
    def _save_trades(self) -> None:
        """
        Save trades to CSV file.
        
        ALWAYS writes the CSV:
        - If trades exist: write full trade data
        - If no trades: write headers only (empty session)
        """
        df = pd.DataFrame(self.trades, columns=LIVE_TRADES_COLUMNS)
        df.to_csv(LIVE_TRADES_FILE, index=False)
        
        if len(self.trades) > 0:
            self.logger.info(f"Saved {len(self.trades)} trades to {LIVE_TRADES_FILE}")
        else:
            self.logger.info(f"Saved empty session (headers only) to {LIVE_TRADES_FILE}")
    
    def get_trades_df(self) -> pd.DataFrame:
        """Get trades as DataFrame."""
        return pd.DataFrame(self.trades)


def run_live_trading(max_iterations: int = None) -> List[Dict[str, Any]]:
    """
    Convenience function to run live trading.
    
    Args:
        max_iterations: Max iterations (None for infinite)
        
    Returns:
        List of trades
    """
    executor = LiveExecutor()
    return executor.run(max_iterations)


if __name__ == "__main__":
    # Run live trading
    print("Starting live trading on Binance Testnet...")
    print("Press Ctrl+C to stop")
    trades = run_live_trading()
    print(f"\nCompleted with {len(trades)} trades")
