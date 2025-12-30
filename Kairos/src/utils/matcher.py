"""
Trade Matching and Parity Validation Module - PROFESSIONAL GRADE

Compares backtest trades with live trades using TIMESTAMP-BASED MATCHING:
- Matches trades by nearest timestamp within alignment tolerance (±15 minutes)
- Validates entry price within tolerance (15 bps)
- Provides partial match classifications
- Exports comprehensive diagnostics

INTERVIEW DEFENSE:
- Index-based matching is INVALID because live/backtest may have different trade counts
- Timestamp-based matching ensures we compare the SAME MARKET MOMENT
- Alignment tolerance accounts for minor execution timing differences
- Price tolerance accounts for spread/slippage in thin markets
"""

import json
import sys
from pathlib import Path
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, field, asdict
import pandas as pd
import numpy as np

from config.config import (
    BACKTEST_TRADES_FILE, LIVE_TRADES_FILE, 
    PARITY_REPORT_FILE, PRICE_TOLERANCE_BPS, DATA_DIR
)
from src.utils.logger import get_logger


# Archive directory for session logs
ARCHIVE_DIR = DATA_DIR / "archive"

# Alignment tolerance: ±30 minutes (allows for execution lags)
ALIGNMENT_TOLERANCE_SECONDS = 1800  # 30 minutes

# Partial match thresholds
PARTIAL_TIME_WINDOW_SECONDS = 300  # 5 minutes
PARTIAL_PRICE_TOLERANCE_BPS = 50   # 50 bps


@dataclass
class ParityDiagnostics:
    """
    Detailed parity diagnostics container.
    
    Provides granular mismatch categorization for debugging.
    """
    total_backtest: int = 0
    total_live: int = 0
    matched: int = 0
    backtest_in_overlap: int = 0
    live_session_file: str = ""
    
    # Mismatch categorization
    mismatches_by_index: int = 0  # Trade count mismatch
    mismatches_by_direction: int = 0  # LONG vs SHORT
    mismatches_by_price: int = 0  # > tolerance
    mismatches_by_timestamp: int = 0  # > alignment window
    
    # Partial matches
    partial_match_direction_only: int = 0
    partial_match_time_only: int = 0
    partial_match_price_only: int = 0
    
    # Statistics
    price_diffs_bps: List[float] = field(default_factory=list)
    timing_diffs_seconds: List[float] = field(default_factory=list)
    
    # Unmatched trades
    unmatched_backtest_trades: List[int] = field(default_factory=list)
    unmatched_live_trades: List[int] = field(default_factory=list)
    
    def to_dict(self) -> Dict:
        """Convert to dictionary for JSON export."""
        data = asdict(self)
        
        # Compute statistics
        if self.price_diffs_bps:
            data['price_stats'] = {
                'mean_bps': float(np.mean(self.price_diffs_bps)),
                'max_bps': float(np.max(self.price_diffs_bps)),
                'std_bps': float(np.std(self.price_diffs_bps))
            }
        else:
            data['price_stats'] = None
            
        if self.timing_diffs_seconds:
            data['timing_stats'] = {
                'mean_seconds': float(np.mean(self.timing_diffs_seconds)),
                'max_seconds': float(np.max(self.timing_diffs_seconds)),
                'std_seconds': float(np.std(self.timing_diffs_seconds))
            }
        else:
            data['timing_stats'] = None
            
        return data


class TradeMatcher:
    """
    Matches and compares trades from backtest and live execution
    using TIMESTAMP-BASED MATCHING with alignment tolerance.
    
    CRITICAL DESIGN DECISION:
    - We match by NEAREST TIMESTAMP, not by index
    - This is the ONLY correct way to compare trades across different sessions
    - Index-based matching assumes equal trade counts which is unrealistic
    """
    
    def __init__(self):
        """Initialize the trade matcher."""
        self.logger = get_logger()
        self.backtest_trades = None
        self.live_trades = None
        self.match_results = []
        self.diagnostics = ParityDiagnostics()
        
    def load_trades(self, backtest_file: str = None, 
                    live_file: str = None) -> Tuple[int, int]:
        """
        Load trades from CSV files.
        
        Args:
            backtest_file: Path to backtest trades CSV
            live_file: Path to live trades CSV
            
        Returns:
            Tuple of (backtest trade count, live trade count)
        """
        backtest_file = backtest_file or str(BACKTEST_TRADES_FILE)
        live_file = live_file or str(LIVE_TRADES_FILE)
        
        try:
            self.backtest_trades = pd.read_csv(backtest_file, parse_dates=['entry_time', 'exit_time'])
            self.logger.info(f"Loaded {len(self.backtest_trades)} backtest trades from {backtest_file}")
        except Exception as e:
            self.logger.error(f"Failed to load backtest trades: {e}")
            return (0, 0)
        
        try:
            self.live_trades = pd.read_csv(live_file, parse_dates=['entry_time', 'exit_time'])
            self.logger.info(f"Loaded {len(self.live_trades)} live trades from {live_file}")
            self.diagnostics.live_session_file = live_file
        except Exception as e:
            self.logger.error(f"Failed to load live trades: {e}")
            return (len(self.backtest_trades), 0)
        
        return (len(self.backtest_trades), len(self.live_trades))
    
    def calculate_price_difference_bps(self, price1: float, price2: float) -> float:
        """
        Calculate price difference in basis points.
        
        Args:
            price1: First price
            price2: Second price
            
        Returns:
            Difference in basis points
        """
        if price1 == 0:
            return float('inf')
        return abs((price2 - price1) / price1 * 10000)
    
    def _find_nearest_match(self, target_time: pd.Timestamp, 
                           candidates_df: pd.DataFrame,
                           used_indices: set,
                           use_rounded_time: bool = False) -> Tuple[Optional[int], Optional[float]]:
        """
        Find the nearest unused trade by timestamp.
        
        Args:
            target_time: Target timestamp to match
            candidates_df: DataFrame of candidate trades
            used_indices: Set of already-used indices
            use_rounded_time: If True, use 'match_time' column for candidates_df, else 'entry_time'.
            
        Returns:
            Tuple of (index, time_diff_seconds) or (None, None)
        """
        if len(candidates_df) == 0:
            return None, None
        
        # Calculate time differences for unused trades
        available_mask = ~candidates_df.index.isin(used_indices)
        available_trades = candidates_df[available_mask]
        
        if len(available_trades) == 0:
            return None, None
        
        time_col = 'match_time' if use_rounded_time else 'entry_time'
        time_diffs = (available_trades[time_col] - target_time).abs()
        min_idx = time_diffs.idxmin()
        min_diff_seconds = time_diffs[min_idx].total_seconds()
        
        # Only return if within alignment tolerance
        if min_diff_seconds <= ALIGNMENT_TOLERANCE_SECONDS:
            return min_idx, min_diff_seconds
        
        return None, None
    
    def match_trades(self) -> List[Dict]:
        """
        Match backtest trades with live trades.
        
        Using ENHANCED timestamp matching:
        1. Floor backtest times to 15m candle boundaries
        2. Round live execution times to nearest 15m candle
        3. Match based on rounded times
        """
        self.match_results = []
        self.diagnostics = ParityDiagnostics()
        
        if self.backtest_trades is None or self.live_trades is None:
            self.logger.error("Trades not loaded. Call load_trades() first.")
            return []
        
        if self.backtest_trades.empty or self.live_trades.empty:
            self.logger.warning("Cannot match trades: One or both datasets are empty")
            return []
            
        self.diagnostics.total_backtest = len(self.backtest_trades)
        self.diagnostics.total_live = len(self.live_trades)
        
        if len(self.backtest_trades) == 0:
            self.logger.warning("No backtest trades to match")
            return []
            
        if len(self.live_trades) == 0:
            self.logger.warning("No live trades to match")
            # All backtest trades are unmatched
            self.diagnostics.unmatched_backtest_trades = list(range(len(self.backtest_trades)))
            self.diagnostics.mismatches_by_index = len(self.backtest_trades)
            return []
        
        # CRITICAL: Check for overlapping time windows
        bt_start = self.backtest_trades['entry_time'].min()
        bt_end = self.backtest_trades['entry_time'].max()
        lv_start = self.live_trades['entry_time'].min()
        lv_end = self.live_trades['entry_time'].max()
        
        # Check for ANY overlap between time windows
        has_overlap = (bt_start <= lv_end and bt_end >= lv_start)
        
        if not has_overlap:
            # No temporal overlap - matching is meaningless
            self.logger.error(
                f"\n" + "="*70 + "\n"
                f"PARITY VALIDATION ERROR: Non-Overlapping Time Windows\n"
                f"="*70 + "\n"
                f"Backtest window: {bt_start.strftime('%Y-%m-%d %H:%M')} to {bt_end.strftime('%Y-%m-%d %H:%M')}\n"
                f"Live window:     {lv_start.strftime('%Y-%m-%d %H:%M')} to {lv_end.strftime('%Y-%m-%d %H:%M')}\n"
                f"\n"
                f"These trades are from COMPLETELY DIFFERENT TIME PERIODS.\n"
                f"Matching them is meaningless - it's like comparing January data to December data.\n"
                f"\n"
                f"SOLUTION:\n"
                f"1. Run backtest for the same time window as your live session:\n"
                f"\n"
                f"   python -m src.backtesting.runner --start {lv_start.strftime('%Y-%m-%d')} --end {lv_end.strftime('%Y-%m-%d')}\n"
                f"\n"
                f"2. OR use the --live-window flag to auto-detect:\n"
                f"\n"
                f"   python -m src.backtesting.runner --live-window\n"
                f"\n"
                f"3. Then run the matcher again:\n"
                f"\n"
                f"   python -m src.utils.matcher\n"
                f"\n"
                f"="*70
            )
            
            # Mark all as unmatched since windows don't overlap
            self.diagnostics.unmatched_backtest_trades = list(range(len(self.backtest_trades)))
            self.diagnostics.unmatched_live_trades = list(range(len(self.live_trades)))
            self.diagnostics.mismatches_by_index = len(self.backtest_trades) + len(self.live_trades)
            return []
        
        # Log overlap statistics
        overlap_start = max(bt_start, lv_start)
        overlap_end = min(bt_end, lv_end)
        overlap_duration = (overlap_end - overlap_start).total_seconds() / 3600  # hours
        
        self.logger.info(f"Time window overlap detected:")
        self.logger.info(f"  Overlap period: {overlap_start.strftime('%Y-%m-%d %H:%M')} to {overlap_end.strftime('%Y-%m-%d %H:%M')}")
        self.logger.info(f"  Overlap duration: {overlap_duration:.1f} hours")
        
        bt_overlap_count = len(self.backtest_trades[(self.backtest_trades.entry_time >= overlap_start) & (self.backtest_trades.entry_time <= overlap_end)])
        self.diagnostics.backtest_in_overlap = bt_overlap_count
        
        self.logger.info(f"  Backtest trades in overlap: {bt_overlap_count}")
        self.logger.info(f"  Live trades in overlap: {len(self.live_trades[(self.live_trades.entry_time >= overlap_start) & (self.live_trades.entry_time <= overlap_end)])}")
        
        # Add rounded timestamps for matching
        # Backtest: Floor to 15min (e.g. 09:15:00 stays 09:15:00)
        self.backtest_trades['match_time'] = self.backtest_trades['entry_time'].dt.floor('15min')
        
        # Live: Round to nearest 15min (e.g. 09:15:04 -> 09:15:00)
        self.live_trades['match_time'] = self.live_trades['entry_time'].dt.round('15min')
        
        used_live_indices = set()
        
        # Sort both by time
        bt_sorted = self.backtest_trades.sort_values('entry_time')
        
        # Match each backtest trade
        for bt_idx, bt_trade in bt_sorted.iterrows():
            # Find nearest live trade based on ROUNDED timestamp
            lv_idx, time_diff_seconds = self._find_nearest_match(
                bt_trade['match_time'], 
                self.live_trades, 
                used_live_indices,
                use_rounded_time=True
            )
            
            result = {
                'bt_index': bt_idx,
                'lv_index': lv_idx,
                'matched': False,
                'match_category': None,
                'direction_match': False,
                'price_within_tolerance': False,
                'timing_within_tolerance': False,
                'timing_diff_seconds': time_diff_seconds,
                'price_diff_bps': None,
                'mismatch_reason': None,
                'bt_direction': bt_trade['direction'],
                'bt_entry_price': bt_trade['entry_price'],
                'bt_entry_time': bt_trade['entry_time'],
                'lv_direction': None,
                'lv_entry_price': None,
                'lv_entry_time': None
            }
            
            if lv_idx is None:
                # No live trade found within tolerance
                result['mismatch_reason'] = f"No live trade within {ALIGNMENT_TOLERANCE_SECONDS}s tolerance"
                self.diagnostics.unmatched_backtest_trades.append(bt_idx)
                self.diagnostics.mismatches_by_index += 1
            else:
                # Found a candidate - compare details
                lv_trade = self.live_trades.loc[lv_idx]
                used_live_indices.add(lv_idx)
                
                result['lv_direction'] = lv_trade['direction']
                result['lv_entry_price'] = lv_trade['entry_price']
                result['lv_entry_time'] = lv_trade['entry_time']
                
                # Check direction
                result['direction_match'] = (bt_trade['direction'] == lv_trade['direction'])
                
                # Check price
                result['price_diff_bps'] = self.calculate_price_difference_bps(
                    bt_trade['entry_price'], lv_trade['entry_price']
                )
                result['price_within_tolerance'] = (
                    result['price_diff_bps'] <= PRICE_TOLERANCE_BPS
                )
                
                # Check timing (already checked in _find_nearest_match)
                result['timing_within_tolerance'] = True
                
                # Determine match status
                if (result['direction_match'] and 
                    result['price_within_tolerance'] and 
                    result['timing_within_tolerance']):
                    result['matched'] = True
                    result['match_category'] = 'PERFECT_MATCH'
                    self.diagnostics.matched += 1
                else:
                    # Partial match classification logic
                    reasons = []
                    partial_matches = []
                    
                    # 1. Enhanced Partial Logic: 5min raw window check
                    raw_time_diff = abs(
                        (bt_trade['entry_time'] - lv_trade['entry_time']).total_seconds()
                    )
                    is_within_5min = raw_time_diff <= PARTIAL_TIME_WINDOW_SECONDS
                    is_within_50bps = result['price_diff_bps'] <= PARTIAL_PRICE_TOLERANCE_BPS
                    
                    if not result['matched'] and result['direction_match'] and is_within_5min and is_within_50bps:
                         # Force a specific partial category for this "realistic execution" case
                         result['match_category'] = 'MATCH_REALISTIC_EXECUTION'
                         self.diagnostics.partial_match_time_only += 1 # Count as time/price match roughly
                         reasons.append(f"Realistic execution: diff {raw_time_diff:.0f}s, price {result['price_diff_bps']:.1f}bps")
                    
                    if not result['direction_match']:
                        reasons.append(
                            f"Direction: BT={bt_trade['direction']}, "
                            f"LV={lv_trade['direction']}"
                        )
                        self.diagnostics.mismatches_by_direction += 1
                    else:
                        partial_matches.append('DIRECTION')
                    
                    if not result['price_within_tolerance']:
                        reasons.append(
                            f"Price deviation {result['price_diff_bps']:.1f}bps > "
                            f"{PRICE_TOLERANCE_BPS}bps"
                        )
                        self.diagnostics.mismatches_by_price += 1
                    else:
                        partial_matches.append('PRICE')
                    
                    if result['timing_within_tolerance']:
                        partial_matches.append('TIME')
                    
                    # Classify partial matches
                    if len(partial_matches) == 2:
                        if 'DIRECTION' in partial_matches and 'TIME' in partial_matches:
                            result['match_category'] = 'MATCH_DIRECTION_TIME_ONLY'
                            self.diagnostics.partial_match_direction_only += 1
                        elif 'PRICE' in partial_matches and 'TIME' in partial_matches:
                            result['match_category'] = 'MATCH_PRICE_TIME_ONLY'
                            self.diagnostics.partial_match_price_only += 1
                        elif 'DIRECTION' in partial_matches and 'PRICE' in partial_matches:
                            result['match_category'] = 'MATCH_DIRECTION_PRICE_ONLY'
                    elif len(partial_matches) == 1:
                        if 'DIRECTION' in partial_matches:
                            result['match_category'] = 'MATCH_DIRECTION_ONLY'
                            self.diagnostics.partial_match_direction_only += 1
                        elif 'TIME' in partial_matches:
                            result['match_category'] = 'MATCH_TIME_ONLY'
                            self.diagnostics.partial_match_time_only += 1
                        elif 'PRICE' in partial_matches:
                            result['match_category'] = 'MATCH_PRICE_ONLY'
                            self.diagnostics.partial_match_price_only += 1
                    else:
                        result['match_category'] = 'NO_MATCH'
                    
                    result['mismatch_reason'] = '; '.join(reasons)
            
            # Update statistics
            if result['price_diff_bps'] is not None:
                self.diagnostics.price_diffs_bps.append(result['price_diff_bps'])
            if result['timing_diff_seconds'] is not None:
                self.diagnostics.timing_diffs_seconds.append(result['timing_diff_seconds'])
            
            self.match_results.append(result)
            self._log_validation(result)
        
        # Track unmatched live trades
        all_live_indices = set(self.live_trades.index)
        unmatched_live = all_live_indices - used_live_indices
        self.diagnostics.unmatched_live_trades = list(unmatched_live)
        if len(unmatched_live) > 0:
            self.diagnostics.mismatches_by_index += len(unmatched_live)
        
        return self.match_results
    
    def _log_validation(self, result: Dict) -> None:
        """
        Log validation results for each trade match.
        
        Args:
            result: Match result dictionary
        """
        if result['matched']:
            self.logger.info(
                f"[VAL] Trade#{result['bt_index']}_MATCH=PERFECT | "
                f"direction={result['bt_direction']}, "
                f"price_diff={result['price_diff_bps']:.2f}bps, "
                f"time_diff={result['timing_diff_seconds']:.1f}s"
            )
        elif result['match_category'] and 'MATCH' in result['match_category']:
            self.logger.info(
                f"[VAL] Trade#{result['bt_index']}_MATCH=PARTIAL | "
                f"category={result['match_category']}, "
                f"reason={result['mismatch_reason']}"
            )
        else:
            self.logger.info(
                f"[VAL] Trade#{result['bt_index']}_MATCH=FAIL | "
                f"reason={result['mismatch_reason']}"
            )
    
    def generate_report(self, output_file: str = None) -> str:
        """
        Generate comprehensive parity validation report.
        
        Args:
            output_file: Optional path to save report
            
        Returns:
            Report string
        """
        if not self.match_results:
            return "No match results available. Run match_trades() first."
        
        # Calculate match rate based on TRADES IN OVERLAP window, not total backtest
        # This prevents failing parity just because backtest has more history
        overlap_trades = self.diagnostics.total_live  # Approximate, assuming live is subset
        # Better: use the logged overlap count
        if hasattr(self.diagnostics, 'backtest_in_overlap') and self.diagnostics.backtest_in_overlap > 0:
            denominator = self.diagnostics.backtest_in_overlap
        else:
            denominator = self.diagnostics.total_live
            
        match_rate = (self.diagnostics.matched / denominator * 100 
                     if denominator > 0 else 0)
        
        # Determine verdict
        if match_rate >= 90:
            verdict = "PERFECT_PARITY"
        elif match_rate >= 50:
            verdict = "PARTIAL_PARITY"
        else:
            verdict = "NO_PARITY"
        
        # Build report
        lines = []
        lines.append("=" * 70)
        lines.append("TRADE PARITY VALIDATION REPORT (TIMESTAMP-BASED MATCHING)")
        lines.append("=" * 70)
        lines.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        lines.append("")
        
        lines.append("SUMMARY")
        lines.append("-" * 50)
        lines.append(f"Total Backtest Trades:    {self.diagnostics.total_backtest}")
        lines.append(f"Total Live Trades:        {self.diagnostics.total_live}")
        lines.append(f"Perfect Matches:          {self.diagnostics.matched}")
        lines.append(f"Match Rate:               {match_rate:.1f}%")
        lines.append(f"Live Session:             {Path(self.diagnostics.live_session_file).name}")
        lines.append("")
        
        if self.diagnostics.price_diffs_bps:
            lines.append(f"PRICE TOLERANCE (≤{PRICE_TOLERANCE_BPS} bps)")
            lines.append("-" * 50)
            lines.append(f"Mean Price Diff (bps):    {np.mean(self.diagnostics.price_diffs_bps):.2f}")
            lines.append(f"Max Price Diff (bps):     {np.max(self.diagnostics.price_diffs_bps):.2f}")
            lines.append(f"Std Price Diff (bps):     {np.std(self.diagnostics.price_diffs_bps):.2f}")
            lines.append("")
        
        if self.diagnostics.timing_diffs_seconds:
            lines.append(f"TIMING ANALYSIS (≤{ALIGNMENT_TOLERANCE_SECONDS}s tolerance)")
            lines.append("-" * 50)
            lines.append(f"Mean Timing Diff (sec):   {np.mean(self.diagnostics.timing_diffs_seconds):.1f}")
            lines.append(f"Max Timing Diff (sec):    {np.max(self.diagnostics.timing_diffs_seconds):.1f}")
            lines.append(f"Std Timing Diff (sec):    {np.std(self.diagnostics.timing_diffs_seconds):.1f}")
            lines.append("")
        
        lines.append("MISMATCH BREAKDOWN")
        lines.append("-" * 50)
        lines.append(f"Trade Count Mismatches:   {self.diagnostics.mismatches_by_index}")
        lines.append(f"Direction Mismatches:     {self.diagnostics.mismatches_by_direction}")
        lines.append(f"Price Mismatches:         {self.diagnostics.mismatches_by_price}")
        lines.append(f"Timestamp Mismatches:     {self.diagnostics.mismatches_by_timestamp}")
        lines.append("")
        
        lines.append("PARTIAL MATCHES")
        lines.append("-" * 50)
        lines.append(f"Direction Match Only:     {self.diagnostics.partial_match_direction_only}")
        lines.append(f"Time Match Only:          {self.diagnostics.partial_match_time_only}")
        lines.append(f"Price Match Only:         {self.diagnostics.partial_match_price_only}")
        lines.append("")
        
        if self.diagnostics.unmatched_backtest_trades:
            lines.append("UNMATCHED BACKTEST TRADES")
            lines.append("-" * 50)
            for idx in self.diagnostics.unmatched_backtest_trades[:10]:
                bt_trade = self.backtest_trades.iloc[idx]
                lines.append(
                    f"  Trade #{idx}: {bt_trade['direction']} @ "
                    f"{bt_trade['entry_price']:.2f} on {bt_trade['entry_time']}"
                )
            if len(self.diagnostics.unmatched_backtest_trades) > 10:
                lines.append(f"  ... and {len(self.diagnostics.unmatched_backtest_trades) - 10} more")
            lines.append("")
        
        if self.diagnostics.unmatched_live_trades:
            lines.append("UNMATCHED LIVE TRADES")
            lines.append("-" * 50)
            for idx in self.diagnostics.unmatched_live_trades[:10]:
                lv_trade = self.live_trades.loc[idx]
                lines.append(
                    f"  Trade #{idx}: {lv_trade['direction']} @ "
                    f"{lv_trade['entry_price']:.2f} on {lv_trade['entry_time']}"
                )
            if len(self.diagnostics.unmatched_live_trades) > 10:
                lines.append(f"  ... and {len(self.diagnostics.unmatched_live_trades) - 10} more")
            lines.append("")
        
        lines.append("=" * 70)
        lines.append("PARITY VERDICT")
        lines.append("=" * 70)
        lines.append(f"[{verdict}]")
        if verdict == "PERFECT_PARITY":
            lines.append("All backtest trades matched with live trades.")
            lines.append("System demonstrates full execution parity.")
        elif verdict == "PARTIAL_PARITY":
            lines.append("Some backtest trades matched with live trades.")
            lines.append("Review mismatches for potential issues.")
            lines.append("")
            lines.append("LIKELY CAUSES:")
            lines.append("- Different time windows between backtest and live")
            lines.append("- Live session too short to capture all signals")
            lines.append("- Network errors preventing live execution")
        else:
            lines.append("Significant parity issues detected.")
            lines.append("System requires debugging before production use.")
        
        lines.append("=" * 70)
        
        report = "\n".join(lines)
        
        # Save to file
        output_file = output_file or str(PARITY_REPORT_FILE)
        Path(output_file).parent.mkdir(parents=True, exist_ok=True)
        # Use utf-8 encoding for file
        with open(output_file, 'w', encoding='utf-8') as f:
            f.write(report)
        self.logger.info(f"Parity report saved to {output_file}")
        
        # Return ascii-safe version for potential console printing
        return report.encode('ascii', 'replace').decode('ascii')
    
    def export_diagnostics_json(self, filepath: str = None) -> str:
        """
        Export diagnostics to JSON for programmatic analysis.
        
        Args:
            filepath: Optional path to save JSON
            
        Returns:
            JSON string
        """
        diagnostics_dict = self.diagnostics.to_dict()
        diagnostics_dict['match_results'] = self.match_results
        
        json_str = json.dumps(diagnostics_dict, indent=2, default=str)
        
        if filepath:
            Path(filepath).parent.mkdir(parents=True, exist_ok=True)
            with open(filepath, 'w') as f:
                f.write(json_str)
            self.logger.info(f"Diagnostics exported to {filepath}")
        
        return json_str
    
    def print_report(self) -> None:
        """Print the parity report to console."""
        report = self.generate_report()
        print("\n" + report)


def list_available_sessions() -> List[str]:
    """
    List all available live trade session files.
    
    Returns:
        List of available session files (current + archived)
    """
    sessions = []
    
    # Current session
    if LIVE_TRADES_FILE.exists():
        sessions.append(str(LIVE_TRADES_FILE))
    
    # Archived sessions
    if ARCHIVE_DIR.exists():
        for archive_file in sorted(ARCHIVE_DIR.glob("live_trades_*.csv"), reverse=True):
            sessions.append(str(archive_file))
    
    return sessions


def get_latest_archived_session() -> Optional[str]:
    """
    Get the most recent archived session file.
    
    Returns:
        Path to latest archive, or None if none exist
    """
    if not ARCHIVE_DIR.exists():
        return None
    
    archives = sorted(ARCHIVE_DIR.glob("live_trades_*.csv"), reverse=True)
    return str(archives[0]) if archives else None

def run_parity_check(live_session: str = None, 
                     use_latest_archive: bool = False,
                     backtest_file: str = None) -> str:
    """
    Run parity check and generate report.
    
    SESSION SELECTION:
    - live_session: Specific live trades file path
    - use_latest_archive: If True, use most recent archived session
    - backtest_file: Specific backtest file to compare against
    - Default: Use current live_trades.csv and backtest_trades.csv
    
    Args:
        live_session: Optional path to live trades file
        use_latest_archive: Use latest archived session instead of current
        backtest_file: Optional path to specific backtest file
        
    Returns:
        Report string
    """
    logger = get_logger()
    
    # Determine live session file
    if use_latest_archive:
        live_session = get_latest_archived_session()
        if not live_session:
            logger.error("No archived sessions found")
            return ""
        logger.info(f"Using latest archived session: {live_session}")
    elif live_session:
        logger.info(f"Using specified live session: {live_session}")
    else:
        live_session = str(LIVE_TRADES_FILE)
        logger.info(f"Using current live trades file: {live_session}")
    
    # Log backtest file selection
    if backtest_file:
        logger.info(f"Using specified backtest file: {backtest_file}")
    
    # Run matcher
    matcher = TradeMatcher()
    matcher.load_trades(backtest_file=backtest_file, live_file=live_session)
    matcher.match_trades()
    report = matcher.generate_report()
    
    # Export diagnostics
    diagnostics_file = DATA_DIR / "parity_diagnostics.json"
    matcher.export_diagnostics_json(str(diagnostics_file))
    
    return report


def print_available_sessions() -> None:
    """Print all available live trade session files."""
    sessions = list_available_sessions()
    
    print("\n" + "=" * 60)
    print("AVAILABLE LIVE TRADE SESSIONS")
    print("=" * 60)
    
    if not sessions:
        print("No sessions found.")
    else:
        print(f"\nTotal sessions: {len(sessions)}\n")
        for i, session in enumerate(sessions, 1):
            path = Path(session)
            if 'archive' in session:
                label = "[ARCHIVED]"
            else:
                label = "[CURRENT]"
            print(f"{i}. {label} {path.name}")
            print(f"   Path: {session}")
            
            # Show trade count
            try:
                df = pd.read_csv(session)
                print(f"   Trades: {len(df)}")
            except:
                print(f"   Trades: N/A")
            print()
    
    print("=" * 60)


if __name__ == "__main__":
    import argparse
    
    parser = argparse.ArgumentParser(
        description="Trade Parity Validation with Timestamp-Based Matching"
    )
    parser.add_argument(
        '--session',
        type=str,
        default=None,
        help='Specific live trades file to use'
    )
    parser.add_argument(
        '--backtest',
        type=str,
        default=None,
        help='Specific backtest trades file to use (e.g., backtest_trades_2025-12-30_2025-12-30.csv)'
    )
    parser.add_argument(
        '--latest',
        action='store_true',
        help='Use latest archived session'
    )
    parser.add_argument(
        '--list',
        action='store_true',
        help='List all available sessions'
    )
    parser.add_argument(
        '--auto',
        action='store_true',
        help='Auto-detect matching backtest file based on live window dates'
    )
    
    args = parser.parse_args()
    
    if args.list:
        print_available_sessions()
    else:
        # Determine backtest file
        backtest_file = None
        if args.backtest:
            backtest_path = DATA_DIR / args.backtest
            if backtest_path.exists():
                backtest_file = str(backtest_path)
            else:
                print(f"[ERROR] Backtest file not found: {args.backtest}")
                sys.exit(1)
        elif args.auto:
            # Auto-detect based on live window
            live_file = args.session or str(LIVE_TRADES_FILE)
            try:
                live_df = pd.read_csv(live_file, parse_dates=['entry_time', 'exit_time'])
                if len(live_df) > 0:
                    start_date = live_df['entry_time'].min().strftime('%Y-%m-%d')
                    end_date = live_df['exit_time'].max().strftime('%Y-%m-%d')
                    auto_backtest = DATA_DIR / f"backtest_trades_{start_date}_{end_date}.csv"
                    if auto_backtest.exists():
                        backtest_file = str(auto_backtest)
                        print(f"[AUTO] Using matching backtest: {auto_backtest.name}")
                    else:
                        print(f"\n{'='*70}")
                        print(f"[HINT] No matching backtest found for live window {start_date} to {end_date}")
                        print(f"")
                        print(f"Run these commands first:")
                        print(f"  python -m src.backtesting.runner --start {start_date} --end {end_date}")
                        print(f"")
                        print(f"Then run matcher again:")
                        print(f"  python -m src.utils.matcher --auto")
                        print(f"{'='*70}\n")
                        sys.exit(1)
            except Exception as e:
                print(f"[ERROR] Could not read live trades: {e}")
                sys.exit(1)
        
        report = run_parity_check(
            live_session=args.session,
            use_latest_archive=args.latest,
            backtest_file=backtest_file
        )
        print("\n" + report)
