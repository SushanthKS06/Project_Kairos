"""
Data Management Module for Multi-Timeframe Trading System

Handles:
- Historical OHLCV data fetching from Binance
- Indicator computation (RSI, EMA, ATR)
- Multi-timeframe data alignment
- Data preprocessing for strategy consumption
"""

import pandas as pd
import numpy as np
from datetime import datetime, timedelta
from typing import Tuple, Optional, Dict, Any
import sys
from pathlib import Path

# Add project root to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from config.config import (
    SYMBOL, TIMEFRAME_ENTRY, TIMEFRAME_CONFIRMATION,
    RSI_PERIOD, EMA_PERIOD, ATR_PERIOD, WARMUP_CANDLES
)
from src.utils.logger import get_logger


class DataManager:
    """
    Manages data fetching, indicator computation, and multi-timeframe alignment.
    
    Ensures deterministic indicator values by:
    - Computing only on fully closed candles
    - Precomputing all indicators before use
    - Aligning multi-timeframe data properly
    """
    
    def __init__(self, exchange=None):
        """
        Initialize the data manager.
        
        Args:
            exchange: Optional exchange instance for fetching live data
        """
        self.exchange = exchange
        self.logger = get_logger()
        
    def compute_rsi(self, closes: pd.Series, period: int = RSI_PERIOD) -> pd.Series:
        """
        Compute RSI indicator.
        
        Args:
            closes: Series of closing prices
            period: RSI period (default 14)
            
        Returns:
            Series of RSI values
        """
        delta = closes.diff()
        gain = (delta.where(delta > 0, 0)).rolling(window=period).mean()
        loss = (-delta.where(delta < 0, 0)).rolling(window=period).mean()
        
        rs = gain / loss
        rsi = 100 - (100 / (1 + rs))
        
        return rsi
    
    def compute_ema(self, closes: pd.Series, period: int = EMA_PERIOD) -> pd.Series:
        """
        Compute EMA indicator.
        
        Args:
            closes: Series of closing prices
            period: EMA period (default 200)
            
        Returns:
            Series of EMA values
        """
        return closes.ewm(span=period, adjust=False).mean()
    
    def compute_atr(self, high: pd.Series, low: pd.Series, 
                    close: pd.Series, period: int = ATR_PERIOD) -> pd.Series:
        """
        Compute ATR indicator.
        
        Args:
            high: Series of high prices
            low: Series of low prices
            close: Series of closing prices
            period: ATR period (default 14)
            
        Returns:
            Series of ATR values
        """
        prev_close = close.shift(1)
        
        tr1 = high - low
        tr2 = abs(high - prev_close)
        tr3 = abs(low - prev_close)
        
        true_range = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        atr = true_range.rolling(window=period).mean()
        
        return atr
    
    def add_indicators(self, df: pd.DataFrame, timeframe: str = "15m") -> pd.DataFrame:
        """
        Add all required indicators to OHLCV dataframe.
        
        Args:
            df: OHLCV dataframe with columns [timestamp, open, high, low, close, volume]
            timeframe: Timeframe string for logging
            
        Returns:
            Dataframe with added indicator columns
        """
        df = df.copy()
        
        # Compute RSI
        df['rsi'] = self.compute_rsi(df['close'], RSI_PERIOD)
        
        # Compute EMA (only meaningful for 1h timeframe)
        df['ema200'] = self.compute_ema(df['close'], EMA_PERIOD)
        
        # Compute ATR
        df['atr'] = self.compute_atr(df['high'], df['low'], df['close'], ATR_PERIOD)
        
        # Add previous RSI for crossover detection
        df['rsi_prev'] = df['rsi'].shift(1)
        
        return df
    
    def align_timeframes(self, df_15m: pd.DataFrame, 
                         df_1h: pd.DataFrame) -> pd.DataFrame:
        """
        Align 15m data with corresponding 1h data.
        
        For each 15m candle, attaches the most recent fully closed 1h candle's data.
        
        Args:
            df_15m: 15-minute OHLCV dataframe with indicators
            df_1h: 1-hour OHLCV dataframe with indicators
            
        Returns:
            15m dataframe with aligned 1h indicator values
        """
        df_15m = df_15m.copy()
        
        # Ensure timestamp is datetime
        if not pd.api.types.is_datetime64_any_dtype(df_15m['timestamp']):
            df_15m['timestamp'] = pd.to_datetime(df_15m['timestamp'])
        if not pd.api.types.is_datetime64_any_dtype(df_1h['timestamp']):
            df_1h['timestamp'] = pd.to_datetime(df_1h['timestamp'])
        
        # For each 15m candle, find the most recent closed 1h candle
        # A 1h candle closing at time T is available for 15m candles at T and after
        df_1h_sorted = df_1h.sort_values('timestamp')
        
        # Create mapping columns for 1h data
        aligned_ema200 = []
        aligned_1h_close = []
        
        for idx, row in df_15m.iterrows():
            ts_15m = row['timestamp']
            
            # Find the most recent 1h candle that closed before or at this 15m timestamp
            # The 1h candle timestamp represents the candle close time
            valid_1h = df_1h_sorted[df_1h_sorted['timestamp'] <= ts_15m]
            
            if len(valid_1h) > 0:
                latest_1h = valid_1h.iloc[-1]
                aligned_ema200.append(latest_1h['ema200'])
                aligned_1h_close.append(latest_1h['close'])
            else:
                aligned_ema200.append(np.nan)
                aligned_1h_close.append(np.nan)
        
        df_15m['ema200_1h'] = aligned_ema200
        df_15m['close_1h'] = aligned_1h_close
        
        return df_15m
    
    def fetch_historical_data(self, symbol: str, timeframe: str, 
                              limit: int = 500, 
                              since: Optional[datetime] = None) -> pd.DataFrame:
        """
        Fetch historical OHLCV data from exchange.
        
        Args:
            symbol: Trading pair symbol
            timeframe: Candle timeframe
            limit: Number of candles to fetch
            since: Start timestamp (optional)
            
        Returns:
            OHLCV dataframe
        """
        if self.exchange is None:
            raise ValueError("Exchange not configured for data fetching")
        
        since_ts = int(since.timestamp() * 1000) if since else None
        
        ohlcv = self.exchange.fetch_ohlcv(symbol, timeframe, since=since_ts, limit=limit)
        
        df = pd.DataFrame(ohlcv, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
        df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
        
        return df
    
    def prepare_backtest_data(self, df_15m: pd.DataFrame, 
                              df_1h: pd.DataFrame) -> pd.DataFrame:
        """
        Prepare complete aligned dataset for backtesting.
        
        Args:
            df_15m: Raw 15m OHLCV data
            df_1h: Raw 1h OHLCV data
            
        Returns:
            Fully prepared dataframe with all indicators and alignments
        """
        # Add indicators to both timeframes
        df_15m_ind = self.add_indicators(df_15m, TIMEFRAME_ENTRY)
        df_1h_ind = self.add_indicators(df_1h, TIMEFRAME_CONFIRMATION)
        
        # Align timeframes
        df_aligned = self.align_timeframes(df_15m_ind, df_1h_ind)
        
        # Drop rows with NaN indicators (warmup period)
        df_clean = df_aligned.dropna(subset=['rsi', 'rsi_prev', 'atr', 'ema200_1h'])
        
        self.logger.info(
            f"Prepared {len(df_clean)} candles for backtesting "
            f"(dropped {len(df_aligned) - len(df_clean)} warmup candles)"
        )
        
        return df_clean.reset_index(drop=True)
    
    def load_csv_data(self, filepath_15m: str, filepath_1h: str) -> Tuple[pd.DataFrame, pd.DataFrame]:
        """
        Load OHLCV data from CSV files.
        
        Args:
            filepath_15m: Path to 15m data CSV
            filepath_1h: Path to 1h data CSV
            
        Returns:
            Tuple of (15m dataframe, 1h dataframe)
        """
        df_15m = pd.read_csv(filepath_15m, parse_dates=['timestamp'])
        df_1h = pd.read_csv(filepath_1h, parse_dates=['timestamp'])
        
        return df_15m, df_1h
    
    def generate_sample_data(self, num_15m_candles: int = 1000) -> Tuple[pd.DataFrame, pd.DataFrame]:
        """
        Generate sample OHLCV data for testing.
        
        Creates synthetic but realistic price data with volatility.
        
        Args:
            num_15m_candles: Number of 15m candles to generate
            
        Returns:
            Tuple of (15m dataframe, 1h dataframe)
        """
        np.random.seed(42)  # For reproducibility
        
        # Generate 15m data
        timestamps_15m = pd.date_range(
            start='2024-01-01', 
            periods=num_15m_candles, 
            freq='15min'
        )
        
        # Simulate price with random walk
        initial_price = 45000.0
        returns = np.random.normal(0, 0.002, num_15m_candles)  # 0.2% volatility
        prices = initial_price * np.exp(np.cumsum(returns))
        
        # Generate OHLC from prices
        opens = prices
        closes = prices * (1 + np.random.normal(0, 0.001, num_15m_candles))
        highs = np.maximum(opens, closes) * (1 + np.abs(np.random.normal(0, 0.001, num_15m_candles)))
        lows = np.minimum(opens, closes) * (1 - np.abs(np.random.normal(0, 0.001, num_15m_candles)))
        volumes = np.random.uniform(100, 1000, num_15m_candles)
        
        df_15m = pd.DataFrame({
            'timestamp': timestamps_15m,
            'open': opens,
            'high': highs,
            'low': lows,
            'close': closes,
            'volume': volumes
        })
        
        # Generate 1h data by resampling
        df_15m_temp = df_15m.set_index('timestamp')
        df_1h = df_15m_temp.resample('1h').agg({
            'open': 'first',
            'high': 'max',
            'low': 'min',
            'close': 'last',
            'volume': 'sum'
        }).dropna().reset_index()
        
        return df_15m, df_1h


def get_data_manager(exchange=None) -> DataManager:
    """
    Factory function to create DataManager instance.
    
    Args:
        exchange: Optional exchange instance
        
    Returns:
        DataManager instance
    """
    return DataManager(exchange)
