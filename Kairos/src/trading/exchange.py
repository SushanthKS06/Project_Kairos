"""
Binance Exchange Module

Provides REST API integration with Binance Testnet:
- OHLCV data fetching
- Order placement (limit and market)
- Order status queries
- Account balance retrieval
"""

import ccxt
import time
from datetime import datetime
from typing import Dict, List, Optional, Any, Tuple
import pandas as pd
import sys
from pathlib import Path

# Add project root to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from config.config import (
    BINANCE_TESTNET_API_KEY, BINANCE_TESTNET_SECRET,
    BINANCE_TESTNET_URL, SYMBOL
)
from src.utils.logger import get_logger


class BinanceExchange:
    """
    Binance Testnet REST API wrapper using ccxt.
    
    Handles all exchange interactions:
    - Market data (OHLCV)
    - Order management
    - Account queries
    """
    
    def __init__(self, testnet: bool = True):
        """
        Initialize Binance exchange connection.
        
        Args:
            testnet: Use testnet if True (default), mainnet if False
        """
        self.logger = get_logger()
        self.testnet = testnet
        
        # Configure exchange
        exchange_config = {
            'apiKey': BINANCE_TESTNET_API_KEY,
            'secret': BINANCE_TESTNET_SECRET,
            'enableRateLimit': True,
            'options': {
                'defaultType': 'spot',  # Use spot trading
                'adjustForTimeDifference': True,
            }
        }
        
        if testnet:
            exchange_config['urls'] = {
                'api': {
                    'public': BINANCE_TESTNET_URL + '/api',
                    'private': BINANCE_TESTNET_URL + '/api',
                }
            }
            self.exchange = ccxt.binance(exchange_config)
            self.exchange.set_sandbox_mode(True)
        else:
            self.exchange = ccxt.binance(exchange_config)
        
        self.logger.info(f"Initialized Binance exchange (testnet={testnet})")
    
    def fetch_ohlcv(self, symbol: str = SYMBOL, timeframe: str = '15m',
                    limit: int = 500, since: int = None) -> pd.DataFrame:
        """
        Fetch OHLCV candlestick data.
        
        Args:
            symbol: Trading pair symbol
            timeframe: Candle timeframe
            limit: Number of candles to fetch
            since: Start timestamp in milliseconds
            
        Returns:
            DataFrame with OHLCV data
        """
        try:
            ohlcv = self.exchange.fetch_ohlcv(symbol, timeframe, since=since, limit=limit)
            
            df = pd.DataFrame(ohlcv, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
            df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
            
            return df
            
        except Exception as e:
            self.logger.error(f"Error fetching OHLCV: {e}")
            return pd.DataFrame()
    
    def get_ticker(self, symbol: str = SYMBOL) -> Dict[str, Any]:
        """
        Get current ticker information.
        
        Args:
            symbol: Trading pair symbol
            
        Returns:
            Ticker data with bid, ask, last price
        """
        try:
            ticker = self.exchange.fetch_ticker(symbol)
            return ticker
        except Exception as e:
            self.logger.error(f"Error fetching ticker: {e}")
            return {}
    
    def get_midpoint_price(self, symbol: str = SYMBOL) -> float:
        """
        Get midpoint price between bid and ask.
        
        Args:
            symbol: Trading pair symbol
            
        Returns:
            Midpoint price
        """
        try:
            orderbook = self.exchange.fetch_order_book(symbol, limit=1)
            bid = orderbook['bids'][0][0] if orderbook['bids'] else 0
            ask = orderbook['asks'][0][0] if orderbook['asks'] else 0
            
            if bid > 0 and ask > 0:
                return (bid + ask) / 2
            else:
                # Fallback to last price
                ticker = self.get_ticker(symbol)
                return ticker.get('last', 0)
                
        except Exception as e:
            self.logger.error(f"Error getting midpoint: {e}")
            return 0
    
    def place_limit_order(self, symbol: str, side: str, amount: float,
                          price: float) -> Dict[str, Any]:
        """
        Place a limit order.
        
        Args:
            symbol: Trading pair symbol
            side: 'buy' or 'sell'
            amount: Order quantity
            price: Limit price
            
        Returns:
            Order response
        """
        try:
            order = self.exchange.create_limit_order(symbol, side, amount, price)
            self.logger.order_submit("LIMIT", side.upper(), price, amount, order.get('id'))
            return order
        except Exception as e:
            self.logger.error(f"Error placing limit order: {e}")
            return {'error': str(e)}
    
    def place_market_order(self, symbol: str, side: str, 
                           amount: float) -> Dict[str, Any]:
        """
        Place a market order.
        
        Args:
            symbol: Trading pair symbol
            side: 'buy' or 'sell'
            amount: Order quantity
            
        Returns:
            Order response
        """
        try:
            order = self.exchange.create_market_order(symbol, side, amount)
            price = order.get('average', order.get('price', 0))
            self.logger.order_submit("MARKET", side.upper(), price, amount, order.get('id'))
            return order
        except Exception as e:
            self.logger.error(f"Error placing market order: {e}")
            return {'error': str(e)}
    
    def cancel_order(self, order_id: str, symbol: str = SYMBOL) -> Dict[str, Any]:
        """
        Cancel an open order.
        
        Args:
            order_id: Order ID to cancel
            symbol: Trading pair symbol
            
        Returns:
            Cancellation response
        """
        try:
            result = self.exchange.cancel_order(order_id, symbol)
            self.logger.info(f"Cancelled order {order_id}")
            return result
        except Exception as e:
            self.logger.error(f"Error cancelling order: {e}")
            return {'error': str(e)}
    
    def get_order_status(self, order_id: str, symbol: str = SYMBOL) -> Dict[str, Any]:
        """
        Get order status.
        
        Args:
            order_id: Order ID to check
            symbol: Trading pair symbol
            
        Returns:
            Order status response
        """
        try:
            order = self.exchange.fetch_order(order_id, symbol)
            return order
        except Exception as e:
            self.logger.error(f"Error fetching order status: {e}")
            return {'error': str(e)}
    
    def get_balance(self, currency: str = 'USDT') -> Tuple[float, float]:
        """
        Get account balance for a currency.
        
        Args:
            currency: Currency to check
            
        Returns:
            Tuple of (free balance, total balance)
        """
        try:
            balance = self.exchange.fetch_balance()
            free = balance.get(currency, {}).get('free', 0) or 0
            total = balance.get(currency, {}).get('total', 0) or 0
            return float(free), float(total)
        except Exception as e:
            self.logger.error(f"Error fetching balance: {e}")
            return 0.0, 0.0
    
    def get_open_orders(self, symbol: str = SYMBOL) -> List[Dict]:
        """
        Get all open orders.
        
        Args:
            symbol: Trading pair symbol
            
        Returns:
            List of open orders
        """
        try:
            orders = self.exchange.fetch_open_orders(symbol)
            return orders
        except Exception as e:
            self.logger.error(f"Error fetching open orders: {e}")
            return []
    
    def wait_for_fill(self, order_id: str, symbol: str = SYMBOL,
                      timeout_seconds: float = 3.0) -> Tuple[bool, Dict]:
        """
        Wait for an order to fill with timeout.
        
        Args:
            order_id: Order ID to monitor
            symbol: Trading pair symbol
            timeout_seconds: Maximum wait time
            
        Returns:
            Tuple of (is_filled, order_info)
        """
        start_time = time.time()
        
        while time.time() - start_time < timeout_seconds:
            order = self.get_order_status(order_id, symbol)
            
            if 'error' in order:
                return False, order
            
            status = order.get('status', '')
            
            if status == 'closed':
                return True, order
            elif status in ['canceled', 'cancelled', 'expired', 'rejected']:
                return False, order
            
            time.sleep(0.5)
        
        return False, {'status': 'timeout'}


def get_exchange(testnet: bool = True) -> BinanceExchange:
    """
    Factory function to create exchange instance.
    
    Args:
        testnet: Use testnet if True
        
    Returns:
        BinanceExchange instance
    """
    return BinanceExchange(testnet=testnet)
