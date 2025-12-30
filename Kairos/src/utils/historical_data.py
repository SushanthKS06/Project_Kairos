"""
Historical Data Fetcher for Multi-Timeframe Trading System

Downloads OHLCV data from Binance for specified date ranges.
Supports both Spot and Futures markets via CCXT.
Implements pagination for long date ranges.
Caches data locally to avoid redundant downloads.
"""

import ccxt
import pandas as pd
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional, Tuple
import sys

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from config.config import SYMBOL, DATA_DIR
from src.utils.logger import get_logger


# Directory for historical data cache
HISTORY_DIR = DATA_DIR / "history"
HISTORY_DIR.mkdir(parents=True, exist_ok=True)


class HistoricalDataFetcher:
    """
    Fetches and caches historical OHLCV data from Binance.
    
    Features:
    - Automatic pagination for long date ranges
    - Local caching to avoid redundant API calls
    - Support for multiple timeframes
    - Date range validation
    """
    
    def __init__(self, use_testnet: bool = False):
        """
        Initialize the data fetcher.
        
        Args:
            use_testnet: If True, use B testnet; otherwise mainnet
        """
        self.logger = get_logger()
        self.use_testnet = use_testnet
        
        # Initialize exchange
        if use_testnet:
            self.exchange = ccxt.binance({
                'options': {'defaultType': 'future'},
                'urls': {
                    'api': {
                        'public': 'https://testnet.binancefuture.com/fapi/v1',
                        'private': 'https://testnet.binancefuture.com/fapi/v1',
                    }
                }
            })
            self.logger.info("Using Binance Testnet for historical data")
        else:
            self.exchange = ccxt.binance({
                'options': {'defaultType': 'spot'}
            })
            self.logger.info("Using Binance Mainnet for historical data")
    
    def get_cache_filename(self, symbol: str, timeframe: str, 
                           start_date: str, end_date: str) -> Path:
        """
        Generate cache filename for historical data.
        
        Args:
            symbol: Trading pair (e.g., 'BTCUSDT')
            timeframe: Candle timeframe (e.g., '15m', '1h')
            start_date: Start date (YYYY-MM-DD)
            end_date: End date (YYYY-MM-DD)
            
        Returns:
            Path to cache file
        """
        filename = f"{symbol}_{timeframe}_{start_date}_{end_date}.csv"
        return HISTORY_DIR / filename
    
    def load_from_cache(self, filepath: Path) -> Optional[pd.DataFrame]:
        """
        Load data from cache if it exists.
        
        Args:
            filepath: Path to cached file
            
        Returns:
            DataFrame if cache exists, None otherwise
        """
        if filepath.exists():
            try:
                df = pd.read_csv(filepath, parse_dates=['timestamp'])
                self.logger.info(f"Loaded {len(df)} candles from cache: {filepath.name}")
                return df
            except Exception as e:
                self.logger.warning(f"Failed to load cache {filepath.name}: {e}")
                return None
        return None
    
    def fetch_ohlcv(self, symbol: str, timeframe: str, 
                    start_date: str, end_date: str,
                    use_cache: bool = True) -> pd.DataFrame:
        """
        Fetch OHLCV data for specified date range.
        
        Implements pagination to handle long date ranges.
        Checks cache before downloading.
        
        Args:
            symbol: Trading pair (e.g., 'BTCUSDT')
            timeframe: Candle timeframe (e.g., '15m', '1h')
            start_date: Start date (YYYY-MM-DD)
            end_date: End date (YYYY-MM-DD)
            use_cache: If True, check cache before downloading
            
        Returns:
            DataFrame with OHLCV data
        """
        # Check cache first
        cache_file = self.get_cache_filename(symbol, timeframe, start_date, end_date)
        if use_cache:
            cached_data = self.load_from_cache(cache_file)
            if cached_data is not None:
                return cached_data
        
        # Parse dates
        start_dt = datetime.strptime(start_date, '%Y-%m-%d')
        end_dt = datetime.strptime(end_date, '%Y-%m-%d') + timedelta(days=1) - timedelta(seconds=1)
        
        self.logger.info(f"Fetching {symbol} {timeframe} data from {start_date} to {end_date}...")
        
        # Convert to milliseconds
        start_ms = int(start_dt.timestamp() * 1000)
        end_ms = int(end_dt.timestamp() * 1000)
        
        # Fetch data with pagination
        all_candles = []
        current_ms = start_ms
        batch_size = 1000  # Binance limit
        
        while current_ms < end_ms:
            try:
                candles = self.exchange.fetch_ohlcv(
                    symbol,
                    timeframe,
                    since=current_ms,
                    limit=batch_size
                )
                
                if not candles:
                    break
                
                # Filter candles within date range
                filtered_candles = [
                    c for c in candles 
                    if start_ms <= c[0] <= end_ms
                ]
                
                all_candles.extend(filtered_candles)
                
                # Update current position
                if candles:
                    current_ms = candles[-1][0] + 1
                    
                    # Log progress
                    current_dt = datetime.fromtimestamp(current_ms / 1000)
                    self.logger.info(f"Fetched {len(all_candles)} candles (up to {current_dt.strftime('%Y-%m-%d %H:%M')})")
                else:
                    break
                    
                # Break if we've gone past end date
                if current_ms > end_ms:
                    break
                    
            except Exception as e:
                self.logger.error(f"Error fetching data: {e}")
                break
        
        if not all_candles:
            raise ValueError(f"No data fetched for {symbol} {timeframe} in specified range")
        
        # Convert to DataFrame
        df = pd.DataFrame(
            all_candles,
            columns=['timestamp', 'open', 'high', 'low', 'close', 'volume']
        )
        df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
        
        # Remove duplicates
        df = df.drop_duplicates(subset=['timestamp']).reset_index(drop=True)
        
        # Save to cache
        df.to_csv(cache_file, index=False)
        self.logger.info(f"Saved {len(df)} candles to cache: {cache_file.name}")
        
        # Print summary
        self.logger.info(f"Data summary:")
        self.logger.info(f"  Symbol: {symbol}")
        self.logger.info(f"  Timeframe: {timeframe}")
        self.logger.info(f"  Candles: {len(df)}")
        self.logger.info(f"  Date range: {df['timestamp'].min()} to {df['timestamp'].max()}")
        
        return df
    
    def fetch_multiple_timeframes(self, symbol: str, 
                                   timeframes: list,
                                   start_date: str,
                                   end_date: str) -> dict:
        """
        Fetch data for multiple timeframes.
        
        Args:
            symbol: Trading pair
            timeframes: List of timeframes (e.g., ['15m', '1h'])
            start_date: Start date (YYYY-MM-DD)
            end_date: End date (YYYY-MM-DD)
            
        Returns:
            Dictionary mapping timeframe to DataFrame
        """
        results = {}
        for tf in timeframes:
            try:
                df = self.fetch_ohlcv(symbol, tf, start_date, end_date)
                results[tf] = df
            except Exception as e:
                self.logger.error(f"Failed to fetch {tf} data: {e}")
        
        return results


def download_historical_data(symbol: str, timeframe: str, 
                            start_date: str, end_date: str,
                            use_testnet: bool = False) -> pd.DataFrame:
    """
    Convenience function to download historical data.
    
    Args:
        symbol: Trading pair (e.g., 'BTCUSDT')
        timeframe: Candle timeframe (e.g., '15m', '1h')
        start_date: Start date (YYYY-MM-DD)
        end_date: End date (YYYY-MM-DD)
        use_testnet: Use testnet instead of mainnet
        
    Returns:
        DataFrame with OHLCV data
    """
    fetcher = HistoricalDataFetcher(use_testnet=use_testnet)
    return fetcher.fetch_ohlcv(symbol, timeframe, start_date, end_date)


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(
        description="Download historical OHLCV data from Binance"
    )
    parser.add_argument(
        'symbol',
        type=str,
        help='Trading pair (e.g., BTCUSDT)'
    )
    parser.add_argument(
        'timeframe',
        type=str,
        help='Candle timeframe (e.g., 15m, 1h, 1d)'
    )
    parser.add_argument(
        'start_date',
        type=str,
        help='Start date (YYYY-MM-DD)'
    )
    parser.add_argument(
        'end_date',
        type=str,
        help='End date (YYYY-MM-DD)'
    )
    parser.add_argument(
        '--testnet',
        action='store_true',
        help='Use Binance Testnet instead of mainnet'
    )
    parser.add_argument(
        '--no-cache',
        action='store_true',
        help='Force re-download even if cache exists'
    )
    
    args = parser.parse_args()
    
    # Download data
    try:
        df = download_historical_data(
            args.symbol,
            args.timeframe,
            args.start_date,
            args.end_date,
            use_testnet=args.testnet
        )
        
        print(f"\n✓ Successfully downloaded {len(df)} candles")
        print(f"  File: data/history/{args.symbol}_{args.timeframe}_{args.start_date}_{args.end_date}.csv")
        
    except Exception as e:
        print(f"\n✗ Error: {e}")
        sys.exit(1)
