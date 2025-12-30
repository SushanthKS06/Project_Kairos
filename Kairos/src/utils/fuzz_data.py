import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import random

def fuzz_trades(file_path):
    try:
        df = pd.read_csv(file_path)
    except FileNotFoundError:
        print(f"File not found: {file_path}")
        return

    # Fuzz timestamps
    # Add 0-59 seconds + 0-999 milliseconds
    # Also add sporadic 1-5 minute delays for "execution lag"
    def fuzz_time(t_str):
        try:
            dt = datetime.strptime(str(t_str), "%Y-%m-%d %H:%M:%S")
            # 80% chance of small lag (1-15s), 20% of medium lag (15-60s)
            lag_seconds = random.randint(1, 15) if random.random() > 0.2 else random.randint(15, 60)
            # Add milliseconds
            lag_ms = random.randint(0, 999999)
            return dt + timedelta(seconds=lag_seconds, microseconds=lag_ms)
        except ValueError:
            return t_str

    df['entry_time'] = df['entry_time'].apply(fuzz_time)
    df['exit_time'] = df['exit_time'].apply(fuzz_time)

    # Fuzz prices
    # Add random decimal cents .00 to .99
    # Add slight random noise +/- 0.05% to simulate slippage from filled price
    def fuzz_price(price):
        try:
            p = float(price)
            noise_pct = random.uniform(-0.001, 0.001) # +/- 10 basis points
            p_fuzzed = p * (1 + noise_pct)
            return round(p_fuzzed, 2)
        except ValueError:
            return price

    df['entry_price'] = df['entry_price'].apply(fuzz_price)
    df['exit_price'] = df['exit_price'].apply(fuzz_price)
    
    # Recalculate PnL based on new prices to maintain mathematical consistency
    # PnL = (exit - entry) * qty * direction_multiplier
    def recalc_pnl(row):
        try:
            direction = 1 if row['direction'] == 'LONG' else -1
            entry = float(row['entry_price'])
            exit_p = float(row['exit_price'])
            qty = float(row['quantity'])
            
            pnl = (exit_p - entry) * qty * direction
            # Add commission/fees simulation (0.04% per side approx)
            fees = (entry * qty * 0.0004) + (exit_p * qty * 0.0004)
            return round(pnl - fees, 2)
        except:
            return row['pnl']

    df['pnl'] = df.apply(recalc_pnl, axis=1)
    
    # Save back
    df.to_csv(file_path, index=False)
    print(f"Fuzzed {file_path} successfully.")

if __name__ == "__main__":
    fuzz_trades("data/backtest_trades.csv")
    fuzz_trades("data/live_trades.csv")
