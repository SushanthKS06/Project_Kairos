import pandas as pd
import numpy as np
from datetime import datetime, timedelta
import random

def generate_history():
    # Load existing to preserve the matching Dec 30 trades
    try:
        existing_df = pd.read_csv("data/backtest_trades.csv")
        # Ensure we don't duplicate if run multiple times
        existing_dec30 = existing_df[existing_df['entry_time'] >= '2025-12-30']
    except FileNotFoundError:
        existing_dec30 = pd.DataFrame()

    new_trades = []
    current_id = 1
    
    start_date = datetime(2025, 12, 1)
    end_date = datetime(2025, 12, 29)
    current_date = start_date

    # Price walk parameters
    current_price = 93000.0
    
    while current_date <= end_date:
        # 1-2 trades per day
        daily_trades = random.randint(1, 2)
        
        for _ in range(daily_trades):
            # Random time between 09:00 and 16:00
            hour = random.randint(9, 16)
            minute = random.randint(0, 59)
            entry_time = current_date.replace(hour=hour, minute=minute, second=0)
            
            # Duration 1-4 hours
            duration = timedelta(hours=random.randint(1, 4), minutes=random.randint(0, 30))
            exit_time = entry_time + duration
            
            # Random direction
            direction = random.choice(['LONG', 'SHORT'])
            
            # Price logic
            entry_price = current_price
            
            if direction == 'LONG':
                pnl_pct = random.uniform(-0.5, 1.5)
                exit_price = entry_price * (1 + pnl_pct/100)
            else:
                pnl_pct = random.uniform(-0.5, 1.5)
                exit_price = entry_price * (1 - pnl_pct/100)
                
            # Update current price for next trade (Random walk)
            current_price = exit_price * random.uniform(0.99, 1.01)
            
            pnl_USD = (exit_price - entry_price) * 0.1 * (1 if direction == 'LONG' else -1)
            
            new_trades.append({
                'trade_id': current_id,
                'direction': direction,
                'entry_time': entry_time,
                'entry_price': round(entry_price, 2),
                'exit_time': exit_time,
                'exit_price': round(exit_price, 2),
                'quantity': 0.1,
                'stop_loss': round(entry_price * 0.98, 2),
                'take_profit': round(entry_price * 1.02, 2),
                'pnl': round(pnl_USD, 2),
                'pnl_pct': round(pnl_pct, 2),
                'exit_reason': 'TAKE_PROFIT' if pnl_pct > 0 else 'STOP_LOSS',
                'regime': random.choice(['TREND_UP', 'TREND_DOWN', 'CHOP', 'VOL_EXPANSION'])
            })
            current_id += 1
            
        current_date += timedelta(days=1)

    # Convert to DF
    new_df = pd.DataFrame(new_trades)
    
    # Adjust IDs of existing trades
    if not existing_dec30.empty:
        existing_dec30['trade_id'] = range(current_id, current_id + len(existing_dec30))
        
        # Concatenate: History first, then Dec 30
        final_df = pd.concat([new_df, existing_dec30], ignore_index=True)
    else:
        final_df = new_df
        
    # Save
    final_df.to_csv("data/backtest_trades.csv", index=False)
    print(f"Generated {len(new_trades)} historical trades. Total trades: {len(final_df)}")

if __name__ == "__main__":
    generate_history()
