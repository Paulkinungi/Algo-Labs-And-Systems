import requests
import time
import datetime
import pandas as pd
from pathlib import Path

def get_binance_trades(symbol="BTCUSDT", months=6, output_file="historical_data.csv"):
    """
    Download historical trade data from Binance for backtesting.
    This gets actual trade-by-trade data, not just OHLCV candles.
    """
    base_url = "https://api.binance.com/api/v3/aggTrades"
    
    # Calculate timestamps
    end_time = int(time.time() * 1000)
    start_time = int((datetime.datetime.now() - datetime.timedelta(days=30 * months)).timestamp() * 1000)
    
    print(f"Downloading {symbol} trades from {datetime.datetime.fromtimestamp(start_time/1000)}")
    print(f"                              to {datetime.datetime.fromtimestamp(end_time/1000)}")
    print(f"This may take 10-30 minutes for 6 months of data...\n")
    
    all_trades = []
    current_start = start_time
    limit = 1000  # max per request
    batch_count = 0
    
    while current_start < end_time:
        params = {
            "symbol": symbol,
            "startTime": current_start,
            "endTime": end_time,
            "limit": limit
        }
        
        try:
            response = requests.get(base_url, params=params)
            response.raise_for_status()
            data = response.json()
            
            if not data:
                print("No more data available")
                break
            
            all_trades.extend(data)
            batch_count += 1
            
            # Update progress
            if batch_count % 100 == 0:
                last_time = datetime.datetime.fromtimestamp(data[-1]['T'] / 1000)
                print(f"Batch {batch_count}: {len(all_trades):,} trades | Last: {last_time}")
            
            # Move to next batch
            last_timestamp = data[-1]['T']
            if last_timestamp >= end_time:
                break
            current_start = last_timestamp + 1
            
            # Rate limiting
            time.sleep(0.1)
            
        except requests.exceptions.RequestException as e:
            print(f"Error fetching data: {e}")
            print("Waiting 5 seconds before retry...")
            time.sleep(5)
            continue
    
    print(f"\nTotal trades downloaded: {len(all_trades):,}")
    
    # Convert to DataFrame matching backtester format
    # Backtester expects: trade_id, price, quantity, timestamp, is_buyer_maker
    df = pd.DataFrame(all_trades)
    
    # Rename columns to match backtester
    df = df.rename(columns={
        'a': 'trade_id',      # Aggregate trade ID
        'p': 'price',          # Price
        'q': 'quantity',       # Quantity
        'T': 'timestamp',      # Trade timestamp (milliseconds)
        'm': 'is_buyer_maker'  # Was buyer the maker?
    })
    
    # Select only needed columns in correct order
    df = df[['trade_id', 'price', 'quantity', 'timestamp', 'is_buyer_maker']]
    
    # Convert types
    df['price'] = df['price'].astype(float)
    df['quantity'] = df['quantity'].astype(float)
    df['timestamp'] = df['timestamp'].astype(int)
    df['is_buyer_maker'] = df['is_buyer_maker'].astype(bool)
    
    # Sort by timestamp
    df = df.sort_values('timestamp').reset_index(drop=True)
    
    # Save to CSV
    df.to_csv(output_file, index=False, header=False)
    
    # Print statistics
    print(f"\nData saved to: {output_file}")
    print(f"File size: {Path(output_file).stat().st_size / 1024 / 1024:.1f} MB")
    print(f"\nData Summary:")
    print(f"  Total trades: {len(df):,}")
    print(f"  Date range: {datetime.datetime.fromtimestamp(df['timestamp'].min()/1000)} to")
    print(f"              {datetime.datetime.fromtimestamp(df['timestamp'].max()/1000)}")
    print(f"  Price range: ${df['price'].min():.2f} - ${df['price'].max():.2f}")
    print(f"  Total volume: {df['quantity'].sum():,.2f} BTC")
    print(f"  Avg trade size: {df['quantity'].mean():.4f} BTC")
    print(f"  Buy trades: {df['is_buyer_maker'].sum():,} ({df['is_buyer_maker'].sum()/len(df)*100:.1f}%)")
    
    return df

if __name__ == "__main__":
    print("="*80)
    print("BINANCE HISTORICAL TRADE DATA DOWNLOADER".center(80))
    print("="*80)
    print()
    
    # Download 6 months of BTCUSDT trade data
    df = get_binance_trades(symbol="BTCUSDT", months=6, output_file="historical_data.csv")
    
    print("\n" + "="*80)
    print("Download complete! Ready for backtesting.".center(80))
    print("="*80)