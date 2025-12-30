"""
Structured Logging Module - ENHANCED

Provides consistent, traceable logging with specific tags for:
- [DATA] - Market data and indicator values
- [SIGNAL] - Trading signal generation
- [ORDER_SUBMIT] - Order submission events
- [ORDER_FILL] - Order fill confirmations
- [EXIT] - Position exit events
- [PERF] - Performance metrics updates (NEW)
- [REGIME] - Market regime classification (NEW)
- [VAL] - Parity validation results (NEW)

Supports JSON output for programmatic log analysis.
"""

import logging
import sys
import json
from datetime import datetime
from typing import Optional, Dict, Any
from pathlib import Path

# Add project root to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent))
from config.config import LOG_LEVEL, LOG_FORMAT, LOG_DATE_FORMAT, VERBOSE_LOGGING, DATA_DIR


class TradingLogger:
    """
    Structured logger for trading system with tagged output format.
    
    Provides traceability: Market Data -> Indicators -> Signal -> Execution -> Exit
    
    NEW TAGS:
    - [PERF]: Equity, Sharpe, drawdown updates
    - [REGIME]: Market regime classification
    - [VAL]: Parity validation results
    """
    
    def __init__(self, name: str = "TradingSystem", json_output: bool = False):
        """
        Initialize the trading logger.
        
        Args:
            name: Logger name for identification
            json_output: If True, output logs in JSON format
        """
        self.logger = logging.getLogger(name)
        self.logger.setLevel(getattr(logging, LOG_LEVEL))
        self.json_output = json_output
        self.json_logs: list = []
        
        # Clear any existing handlers
        self.logger.handlers.clear()
        
        # Console handler
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(getattr(logging, LOG_LEVEL))
        
        # Custom formatter
        formatter = logging.Formatter(LOG_FORMAT, datefmt=LOG_DATE_FORMAT)
        console_handler.setFormatter(formatter)
        
        self.logger.addHandler(console_handler)
        self.verbose = VERBOSE_LOGGING
    
    def _log_json(self, tag: str, data: Dict[str, Any]) -> None:
        """Store log entry for JSON export."""
        if self.json_output:
            entry = {
                'timestamp': datetime.now().isoformat(),
                'tag': tag,
                **data
            }
            self.json_logs.append(entry)
    
    def data(self, timestamp: datetime, close: float, ema200: float, 
             rsi14: float, atr14: float, timeframe: str = "15m") -> None:
        """
        Log market data and indicator values.
        
        Args:
            timestamp: Candle timestamp
            close: Closing price
            ema200: EMA(200) value
            rsi14: RSI(14) value
            atr14: ATR(14) value
            timeframe: Candle timeframe
        """
        if self.verbose:
            self.logger.info(
                f"[DATA] {timestamp} | TF={timeframe} | "
                f"close={close:.2f} | ema200={ema200:.2f} | "
                f"rsi14={rsi14:.2f} | atr14={atr14:.4f}"
            )
            self._log_json('DATA', {
                'candle_time': str(timestamp),
                'timeframe': timeframe,
                'close': close,
                'ema200': ema200,
                'rsi14': rsi14,
                'atr14': atr14
            })
    
    def signal(self, timestamp: datetime, action: str, justification: str) -> None:
        """
        Log trading signal generation.
        
        Args:
            timestamp: Signal timestamp
            action: Signal action (LONG, SHORT, CLOSE, HOLD)
            justification: Reason for the signal
        """
        self.logger.info(
            f"[SIGNAL] {timestamp} | action={action} | reason={justification}"
        )
        self._log_json('SIGNAL', {
            'time': str(timestamp),
            'action': action,
            'reason': justification
        })
    
    def order_submit(self, order_type: str, side: str, price: float, 
                     qty: float, order_id: Optional[str] = None) -> None:
        """
        Log order submission.
        
        Args:
            order_type: Type of order (LIMIT, MARKET)
            side: Order side (BUY, SELL)
            price: Order price
            qty: Order quantity
            order_id: Exchange order ID
        """
        self.logger.info(
            f"[ORDER_SUBMIT] type={order_type} | side={side} | "
            f"price={price:.2f} | qty={qty:.6f} | order_id={order_id}"
        )
        self._log_json('ORDER_SUBMIT', {
            'order_type': order_type,
            'side': side,
            'price': price,
            'quantity': qty,
            'order_id': order_id
        })
    
    def order_fill(self, avg_price: float, qty: float, sl: float, 
                   tp: float, order_id: Optional[str] = None) -> None:
        """
        Log order fill confirmation.
        
        Args:
            avg_price: Average fill price
            qty: Filled quantity
            sl: Stop loss price
            tp: Take profit price
            order_id: Exchange order ID
        """
        self.logger.info(
            f"[ORDER_FILL] avg_price={avg_price:.2f} | qty={qty:.6f} | "
            f"sl={sl:.2f} | tp={tp:.2f} | order_id={order_id}"
        )
        self._log_json('ORDER_FILL', {
            'avg_price': avg_price,
            'quantity': qty,
            'stop_loss': sl,
            'take_profit': tp,
            'order_id': order_id
        })
    
    def exit(self, exit_reason: str, entry_price: float, exit_price: float,
             pnl: float, pnl_pct: float) -> None:
        """
        Log position exit.
        
        Args:
            exit_reason: Reason for exit (TP, SL, RSI_NEUTRAL, MANUAL)
            entry_price: Position entry price
            exit_price: Position exit price
            pnl: Profit/loss in quote currency
            pnl_pct: Profit/loss percentage
        """
        self.logger.info(
            f"[EXIT] reason={exit_reason} | entry={entry_price:.2f} | "
            f"exit={exit_price:.2f} | pnl={pnl:.2f} | pnl_pct={pnl_pct:.2f}%"
        )
        self._log_json('EXIT', {
            'exit_reason': exit_reason,
            'entry_price': entry_price,
            'exit_price': exit_price,
            'pnl': pnl,
            'pnl_pct': pnl_pct
        })
    
    def perf(self, equity: float, sharpe: float, drawdown: float) -> None:
        """
        Log performance metrics update.
        
        NEW: Added for performance tracking.
        
        Args:
            equity: Current account equity
            sharpe: Current Sharpe ratio
            drawdown: Current drawdown percentage
        """
        self.logger.info(
            f"[PERF] equity=${equity:.2f} | sharpe={sharpe:.2f} | "
            f"drawdown={drawdown*100:.2f}%"
        )
        self._log_json('PERF', {
            'equity': equity,
            'sharpe_ratio': sharpe,
            'drawdown_pct': drawdown * 100
        })
    
    def regime(self, timestamp: datetime, regime: str, 
               vol_ratio: float = None, trend: str = None) -> None:
        """
        Log market regime classification.
        
        NEW: Added for regime tracking.
        
        Args:
            timestamp: Regime classification time
            regime: Regime label (TREND_UP, TREND_DOWN, CHOP, VOL_EXPANSION, VOL_CONTRACTION)
            vol_ratio: Optional volatility ratio
            trend: Optional trend description
        """
        vol_str = f" | vol_ratio={vol_ratio:.2f}" if vol_ratio else ""
        trend_str = f" | trend={trend}" if trend else ""
        
        self.logger.info(
            f"[REGIME] {timestamp} | regime={regime}{vol_str}{trend_str}"
        )
        self._log_json('REGIME', {
            'time': str(timestamp),
            'regime': regime,
            'volatility_ratio': vol_ratio,
            'trend': trend
        })
    
    def validation(self, check_type: str, passed: bool, 
                   details: str = None, deviation: float = None) -> None:
        """
        Log parity validation results.
        
        NEW: Added for parity validation tracking.
        
        Args:
            check_type: Type of validation check
            passed: Whether check passed
            details: Optional details about the check
            deviation: Optional deviation value (e.g., bps difference)
        """
        status = "PASS" if passed else "FAIL"
        dev_str = f" | deviation={deviation:.2f}bps" if deviation is not None else ""
        det_str = f" | {details}" if details else ""
        
        self.logger.info(
            f"[VAL] {check_type}={status}{dev_str}{det_str}"
        )
        self._log_json('VAL', {
            'check_type': check_type,
            'passed': passed,
            'details': details,
            'deviation_bps': deviation
        })
    
    def info(self, message: str) -> None:
        """Log general info message."""
        self.logger.info(message)
    
    def warning(self, message: str) -> None:
        """Log warning message."""
        self.logger.warning(message)
    
    def error(self, message: str) -> None:
        """Log error message."""
        self.logger.error(message)
    
    def debug(self, message: str) -> None:
        """Log debug message."""
        self.logger.debug(message)
    
    def trade_summary(self, trade_data: Dict[str, Any]) -> None:
        """
        Log complete trade summary for CSV recording.
        
        Args:
            trade_data: Dictionary containing all trade information
        """
        regime = trade_data.get('regime', 'N/A')
        self.logger.info(
            f"[TRADE] id={trade_data.get('trade_id', 'N/A')} | "
            f"direction={trade_data.get('direction', 'N/A')} | "
            f"entry={trade_data.get('entry_price', 0):.2f} | "
            f"exit={trade_data.get('exit_price', 0):.2f} | "
            f"qty={trade_data.get('quantity', 0):.6f} | "
            f"pnl={trade_data.get('pnl', 0):.2f} | "
            f"regime={regime}"
        )
        self._log_json('TRADE', trade_data)
    
    def export_json_logs(self, filepath: str = None) -> str:
        """
        Export all JSON logs to file.
        
        Args:
            filepath: Optional path to save logs
            
        Returns:
            JSON string of all logs
        """
        json_str = json.dumps(self.json_logs, indent=2, default=str)
        
        if filepath:
            with open(filepath, 'w') as f:
                f.write(json_str)
            self.logger.info(f"JSON logs exported to {filepath}")
        
        return json_str
    
    def clear_json_logs(self) -> None:
        """Clear stored JSON logs."""
        self.json_logs = []


# Global logger instance
_logger_instance: Optional[TradingLogger] = None


def get_logger(name: str = "TradingSystem", json_output: bool = False) -> TradingLogger:
    """
    Get or create the global logger instance.
    
    Args:
        name: Logger name
        json_output: Enable JSON log storage
        
    Returns:
        TradingLogger instance
    """
    global _logger_instance
    if _logger_instance is None:
        _logger_instance = TradingLogger(name, json_output)
    return _logger_instance
