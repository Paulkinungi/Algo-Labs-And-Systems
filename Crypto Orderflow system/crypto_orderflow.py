#!/usr/bin/env python3
"""
Cryptocurrency Order Flow Data Fetcher
Fetches order book and trade data for specified cryptocurrencies, timeframes, and time periods
"""

import ccxt
import pandas as pd
from datetime import datetime, timedelta
import argparse
import time
import sys
from typing import Optional, List, Dict
import json


class CryptoOrderFlowFetcher:
    """Fetch order flow data from cryptocurrency exchanges"""
    
    SUPPORTED_CRYPTOS = {
        '1': {'symbol': 'BTC/USDT', 'name': 'Bitcoin'},
        '2': {'symbol': 'ETH/USDT', 'name': 'Ethereum'},
        '3': {'symbol': 'SOL/USDT', 'name': 'Solana'},
        '4': {'symbol': 'BNB/USDT', 'name': 'Binance Coin'},
        '5': {'symbol': 'XRP/USDT', 'name': 'Ripple'},
        '6': {'symbol': 'ADA/USDT', 'name': 'Cardano'},
        '7': {'symbol': 'DOGE/USDT', 'name': 'Dogecoin'},
        '8': {'symbol': 'AVAX/USDT', 'name': 'Avalanche'},
    }
    
    TIMEFRAMES = {
        '1m': '1 minute',
        '5m': '5 minutes',
        '15m': '15 minutes',
        '30m': '30 minutes',
        '1h': '1 hour',
        '4h': '4 hours',
        '1d': '1 day',
    }
    
    def __init__(self, exchange_name: str = 'binance'):
        """Initialize the fetcher with specified exchange"""
        try:
            exchange_class = getattr(ccxt, exchange_name)
            self.exchange = exchange_class({
                'enableRateLimit': True,
                'options': {'defaultType': 'spot'}
            })
            print(f"✓ Connected to {exchange_name.upper()}")
        except Exception as e:
            print(f"✗ Error connecting to exchange: {e}")
            sys.exit(1)
    
    def fetch_ohlcv(self, symbol: str, timeframe: str, since: int, limit: int = 1000) -> pd.DataFrame:
        """Fetch OHLCV (candlestick) data"""
        try:
            print(f"Fetching OHLCV data for {symbol} ({timeframe})...")
            ohlcv = self.exchange.fetch_ohlcv(symbol, timeframe, since, limit)
            
            df = pd.DataFrame(ohlcv, columns=['timestamp', 'open', 'high', 'low', 'close', 'volume'])
            df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
            df.set_index('timestamp', inplace=True)
            
            return df
        except Exception as e:
            print(f"✗ Error fetching OHLCV data: {e}")
            return pd.DataFrame()
    
    def fetch_trades(self, symbol: str, since: int, limit: int = 1000) -> pd.DataFrame:
        """Fetch recent trades data"""
        try:
            print(f"Fetching trades data for {symbol}...")
            trades = self.exchange.fetch_trades(symbol, since, limit)
            
            df = pd.DataFrame(trades)
            if not df.empty:
                df['timestamp'] = pd.to_datetime(df['timestamp'], unit='ms')
                df = df[['timestamp', 'price', 'amount', 'side', 'cost']]
                df.set_index('timestamp', inplace=True)
            
            return df
        except Exception as e:
            print(f"✗ Error fetching trades: {e}")
            return pd.DataFrame()
    
    def fetch_order_book(self, symbol: str, limit: int = 100) -> Dict:
        """Fetch current order book snapshot"""
        try:
            print(f"Fetching order book for {symbol}...")
            order_book = self.exchange.fetch_order_book(symbol, limit)
            
            return {
                'timestamp': datetime.fromtimestamp(order_book['timestamp'] / 1000),
                'bids': order_book['bids'][:20],  # Top 20 bids
                'asks': order_book['asks'][:20],  # Top 20 asks
                'spread': order_book['asks'][0][0] - order_book['bids'][0][0] if order_book['bids'] and order_book['asks'] else 0
            }
        except Exception as e:
            print(f"✗ Error fetching order book: {e}")
            return {}
    
    def calculate_order_flow_metrics(self, trades_df: pd.DataFrame) -> pd.DataFrame:
        """Calculate order flow metrics from trades"""
        if trades_df.empty:
            return pd.DataFrame()
        
        # Separate buy and sell volumes
        trades_df['buy_volume'] = trades_df.apply(lambda x: x['amount'] if x['side'] == 'buy' else 0, axis=1)
        trades_df['sell_volume'] = trades_df.apply(lambda x: x['amount'] if x['side'] == 'sell' else 0, axis=1)
        
        # Calculate delta (buy volume - sell volume)
        trades_df['delta'] = trades_df['buy_volume'] - trades_df['sell_volume']
        trades_df['cumulative_delta'] = trades_df['delta'].cumsum()
        
        return trades_df
    
    def _convert_timeframe_to_pandas(self, timeframe: str) -> str:
        """Convert exchange timeframe to pandas-compatible frequency string"""
        # Map exchange timeframes to pandas frequency strings
        # Note: pandas uses lowercase for time units in newer versions
        timeframe_map = {
            '1m': '1min',   # 1 minute
            '5m': '5min',   # 5 minutes
            '15m': '15min', # 15 minutes
            '30m': '30min', # 30 minutes
            '1h': '1h',     # 1 hour
            '4h': '4h',     # 4 hours
            '1d': '1d',     # 1 day
        }
        return timeframe_map.get(timeframe, timeframe)
    
    def aggregate_by_timeframe(self, trades_df: pd.DataFrame, timeframe: str) -> pd.DataFrame:
        """Aggregate trades data by specified timeframe"""
        if trades_df.empty:
            return pd.DataFrame()
        
        # Convert timeframe to pandas-compatible format
        pandas_timeframe = self._convert_timeframe_to_pandas(timeframe)
        
        # Resample based on timeframe
        agg_df = trades_df.resample(pandas_timeframe).agg({
            'price': 'ohlc',
            'amount': 'sum',
            'buy_volume': 'sum',
            'sell_volume': 'sum',
            'delta': 'sum'
        })
        
        # Flatten multi-level columns
        if isinstance(agg_df.columns, pd.MultiIndex):
            agg_df.columns = ['_'.join(str(c) for c in col).strip('_') for col in agg_df.columns.values]
        
        # Find the delta column (it might be named 'delta' or 'delta_sum' depending on pandas version)
        delta_col = None
        for col in agg_df.columns:
            if 'delta' in col and 'cumulative' not in col:
                delta_col = col
                break
        
        if delta_col:
            agg_df['cumulative_delta'] = agg_df[delta_col].cumsum()
        
        return agg_df
    
    def export_data(self, data: pd.DataFrame, filename: str, format: str = 'csv'):
        """Export data to file"""
        try:
            if format == 'csv':
                data.to_csv(filename)
                print(f"✓ Data exported to {filename}")
            elif format == 'json':
                data.to_json(filename, orient='index', date_format='iso')
                print(f"✓ Data exported to {filename}")
            elif format == 'excel':
                data.to_excel(filename)
                print(f"✓ Data exported to {filename}")
        except Exception as e:
            print(f"✗ Error exporting data: {e}")


def display_crypto_menu():
    """Display available cryptocurrencies"""
    print("\n" + "="*60)
    print("AVAILABLE CRYPTOCURRENCIES")
    print("="*60)
    for key, crypto in CryptoOrderFlowFetcher.SUPPORTED_CRYPTOS.items():
        print(f"{key}. {crypto['name']} ({crypto['symbol']})")
    print("="*60)


def display_timeframe_menu():
    """Display available timeframes"""
    print("\n" + "="*60)
    print("AVAILABLE TIMEFRAMES")
    print("="*60)
    for key, description in CryptoOrderFlowFetcher.TIMEFRAMES.items():
        print(f"{key}: {description}")
    print("="*60)


def parse_time_period(period_str: str) -> tuple:
    """Parse time period string to start and end datetime
    
    Supported formats:
    - Relative: '5m', '30m', '2h', '3d' (from now backwards)
    - Date only: 'YYYY-MM-DD' or 'YYYY-MM-DD:YYYY-MM-DD'
    - Date with time: 'YYYY-MM-DD HH:MM' or 'YYYY-MM-DD HH:MM:YYYY-MM-DD HH:MM'
    - Today with time: 'HH:MM' or 'HH:MM:HH:MM'
    """
    try:
        period_str = period_str.strip()
        
        # Handle relative time periods (e.g., 5m, 2h, 3d)
        if period_str[-1] in ['m', 'h', 'd'] and period_str[:-1].isdigit():
            amount = int(period_str[:-1])
            unit = period_str[-1]
            end_date = datetime.now()
            
            if unit == 'm':
                start_date = end_date - timedelta(minutes=amount)
            elif unit == 'h':
                start_date = end_date - timedelta(hours=amount)
            elif unit == 'd':
                start_date = end_date - timedelta(days=amount)
            
            return start_date, end_date
        
        # Split by colon to separate start and end
        if ':' in period_str:
            parts = period_str.split(':')
            
            # Handle time-only format (HH:MM:HH:MM) - assumes today
            if len(parts) == 4 and all(p.isdigit() for p in parts):
                today = datetime.now().date()
                start_time = f"{parts[0]}:{parts[1]}"
                end_time = f"{parts[2]}:{parts[3]}"
                start_date = datetime.combine(today, datetime.strptime(start_time, '%H:%M').time())
                end_date = datetime.combine(today, datetime.strptime(end_time, '%H:%M').time())
                return start_date, end_date
            
            # Otherwise split on the middle colon(s) to get start and end strings
            # Find the split point - look for pattern like "2024-01-01 12:30:2024-01-01 15:45"
            middle_idx = len(period_str) // 2
            best_split = period_str.rfind(':', 0, middle_idx)
            if best_split == -1:
                best_split = period_str.find(':', middle_idx)
            
            # Try to find a better split by looking for date patterns
            for i in range(len(period_str) - 10):
                if period_str[i:i+2].isdigit() and period_str[i+2] == '-' and i > 0:
                    if period_str[i-1] in [':', ' ']:
                        start_str = period_str[:i-1].strip()
                        end_str = period_str[i:].strip()
                        break
            else:
                # Fallback: split on first occurrence after checking format
                if ' ' in period_str:
                    # Has time component
                    parts_space = period_str.split(' ')
                    if len(parts_space) >= 4:
                        # Format: YYYY-MM-DD HH:MM:YYYY-MM-DD HH:MM or similar
                        mid = len(parts_space) // 2
                        start_str = ' '.join(parts_space[:mid]).strip()
                        end_str = ' '.join(parts_space[mid:]).strip()
                    else:
                        raise ValueError("Ambiguous format")
                else:
                    # Date only format
                    dates = period_str.split(':')
                    start_str = dates[0].strip()
                    end_str = dates[-1].strip()
        else:
            # Single value provided
            start_str = period_str
            end_str = None
        
        # Parse start date/time
        if ' ' in start_str:
            # Date with time
            start_date = datetime.strptime(start_str, '%Y-%m-%d %H:%M')
        elif start_str.count(':') == 1 and len(start_str) <= 5:
            # Time only for today (HH:MM)
            today = datetime.now().date()
            start_date = datetime.combine(today, datetime.strptime(start_str, '%H:%M').time())
        else:
            # Date only
            start_date = datetime.strptime(start_str, '%Y-%m-%d')
        
        # Parse end date/time
        if end_str:
            if ' ' in end_str:
                # Date with time
                end_date = datetime.strptime(end_str, '%Y-%m-%d %H:%M')
            elif end_str.count(':') == 1 and len(end_str) <= 5:
                # Time only for today (HH:MM)
                today = datetime.now().date()
                end_date = datetime.combine(today, datetime.strptime(end_str, '%H:%M').time())
            else:
                # Date only
                end_date = datetime.strptime(end_str, '%Y-%m-%d')
        else:
            # No end date provided
            if start_date.time() == datetime.min.time():
                # If only date provided, default to 7 days
                end_date = start_date + timedelta(days=7)
            else:
                # If time provided, default to now
                end_date = datetime.now()
        
        return start_date, end_date
        
    except ValueError as e:
        print(f"✗ Invalid date/time format: {e}")
        print("Supported formats:")
        print("  Relative: 5m, 30m, 2h, 3d (from now)")
        print("  Date: YYYY-MM-DD or YYYY-MM-DD:YYYY-MM-DD")
        print("  Date+Time: 'YYYY-MM-DD HH:MM' or 'YYYY-MM-DD HH:MM:YYYY-MM-DD HH:MM'")
        print("  Time only: HH:MM or HH:MM:HH:MM (for today)")
        sys.exit(1)


def interactive_mode():
    """Run in interactive mode with prompts"""
    print("\n" + "="*60)
    print("CRYPTOCURRENCY ORDER FLOW DATA FETCHER")
    print("="*60)
    
    # Select cryptocurrency
    display_crypto_menu()
    crypto_choice = input("\nSelect cryptocurrency (1-8): ").strip()
    
    if crypto_choice not in CryptoOrderFlowFetcher.SUPPORTED_CRYPTOS:
        print("✗ Invalid selection")
        sys.exit(1)
    
    symbol = CryptoOrderFlowFetcher.SUPPORTED_CRYPTOS[crypto_choice]['symbol']
    
    # Select timeframe
    display_timeframe_menu()
    timeframe = input("\nEnter timeframe (e.g., 1m, 5m, 1h, 1d): ").strip().lower()
    
    if timeframe not in CryptoOrderFlowFetcher.TIMEFRAMES:
        print("✗ Invalid timeframe")
        sys.exit(1)
    
    # Enter time period
    print("\nEnter time period:")
    print("  Relative time: 5m, 30m, 2h, 3d (from now)")
    print("  Date only: YYYY-MM-DD or YYYY-MM-DD:YYYY-MM-DD")
    print("  Date+Time: 'YYYY-MM-DD HH:MM' or 'YYYY-MM-DD HH:MM:YYYY-MM-DD HH:MM'")
    print("  Time only (today): HH:MM or HH:MM:HH:MM")
    print("\nExamples:")
    print("  - 30m (last 30 minutes)")
    print("  - 2024-01-15 09:30:2024-01-15 16:30 (specific day, 9:30 AM to 4:30 PM)")
    print("  - 09:30:16:30 (today from 9:30 AM to 4:30 PM)")
    period = input("\nTime period: ").strip()
    
    start_date, end_date = parse_time_period(period)
    
    # Export format
    print("\nExport format options: csv, json, excel")
    export_format = input("Export format (default: csv): ").strip().lower() or 'csv'
    
    return symbol, timeframe, start_date, end_date, export_format


def main():
    parser = argparse.ArgumentParser(
        description='Fetch cryptocurrency order flow data',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Interactive mode
  python crypto_orderflow.py
  
  # Last 30 minutes of data
  python crypto_orderflow.py --symbol BTC/USDT --timeframe 1m --period 30m
  
  # Last 2 hours
  python crypto_orderflow.py --symbol ETH/USDT --timeframe 5m --period 2h
  
  # Specific date range
  python crypto_orderflow.py --symbol BTC/USDT --timeframe 1h --period 2024-01-01:2024-01-31
  
  # Specific date and time range
  python crypto_orderflow.py --symbol BTC/USDT --timeframe 5m --period "2024-01-15 09:30:2024-01-15 16:30"
  
  # Today from 9:30 AM to 4:30 PM
  python crypto_orderflow.py --symbol BTC/USDT --timeframe 1m --period 09:30:16:30
  
  # Quick fetch for last 7 days
  python crypto_orderflow.py --symbol SOL/USDT --timeframe 1h --period 2024-01-25
        """
    )
    
    parser.add_argument('--symbol', type=str, help='Trading pair symbol (e.g., BTC/USDT)')
    parser.add_argument('--timeframe', type=str, help='Timeframe (e.g., 1m, 5m, 1h, 1d)')
    parser.add_argument('--period', type=str, help='Time period. Formats: 5m, 2h, 3d (relative), YYYY-MM-DD:YYYY-MM-DD, "YYYY-MM-DD HH:MM:YYYY-MM-DD HH:MM", HH:MM:HH:MM')
    parser.add_argument('--exchange', type=str, default='binance', help='Exchange name (default: binance)')
    parser.add_argument('--format', type=str, default='csv', choices=['csv', 'json', 'excel'], help='Export format')
    parser.add_argument('--output', type=str, help='Output filename (auto-generated if not specified)')
    
    args = parser.parse_args()
    
    # Run interactive mode if no arguments provided
    if not args.symbol or not args.timeframe or not args.period:
        symbol, timeframe, start_date, end_date, export_format = interactive_mode()
    else:
        symbol = args.symbol
        timeframe = args.timeframe
        start_date, end_date = parse_time_period(args.period)
        export_format = args.format
    
    # Initialize fetcher
    fetcher = CryptoOrderFlowFetcher(args.exchange)
    
    print(f"\n{'='*60}")
    print(f"Fetching data for:")
    print(f"Symbol: {symbol}")
    print(f"Timeframe: {timeframe}")
    print(f"Period: {start_date.strftime('%Y-%m-%d')} to {end_date.strftime('%Y-%m-%d')}")
    print(f"{'='*60}\n")
    
    # Convert to timestamps
    since = int(start_date.timestamp() * 1000)
    until = int(end_date.timestamp() * 1000)
    
    # Fetch OHLCV data
    ohlcv_df = fetcher.fetch_ohlcv(symbol, timeframe, since)
    
    # Fetch trades data
    trades_df = fetcher.fetch_trades(symbol, since)
    
    # Calculate order flow metrics
    if not trades_df.empty:
        trades_df = fetcher.calculate_order_flow_metrics(trades_df)
        
        # Aggregate by timeframe
        aggregated_df = fetcher.aggregate_by_timeframe(trades_df, timeframe)
        
        # Combine with OHLCV data if available
        if not ohlcv_df.empty and not aggregated_df.empty:
            combined_df = ohlcv_df.join(aggregated_df, how='outer')
        else:
            combined_df = aggregated_df if not aggregated_df.empty else ohlcv_df
    else:
        combined_df = ohlcv_df
    
    # Fetch current order book snapshot
    order_book = fetcher.fetch_order_book(symbol)
    
    # Display summary
    print(f"\n{'='*60}")
    print("DATA SUMMARY")
    print(f"{'='*60}")
    print(f"Total candles: {len(ohlcv_df)}")
    print(f"Total trades: {len(trades_df)}")
    if order_book:
        print(f"Current spread: ${order_book['spread']:.2f}")
        print(f"Best bid: ${order_book['bids'][0][0]:.2f}" if order_book['bids'] else "N/A")
        print(f"Best ask: ${order_book['asks'][0][0]:.2f}" if order_book['asks'] else "N/A")
    
    if not trades_df.empty:
        print(f"\nOrder Flow Metrics:")
        print(f"Total buy volume: {trades_df['buy_volume'].sum():.2f}")
        print(f"Total sell volume: {trades_df['sell_volume'].sum():.2f}")
        print(f"Net delta: {trades_df['delta'].sum():.2f}")
        print(f"Final cumulative delta: {trades_df['cumulative_delta'].iloc[-1]:.2f}")
    
    # Generate output filename if not specified
    if args.output:
        output_file = args.output
    else:
        safe_symbol = symbol.replace('/', '_')
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        ext = export_format if export_format != 'excel' else 'xlsx'
        output_file = f"orderflow_{safe_symbol}_{timeframe}_{timestamp}.{ext}"
    
    # Export data
    if not combined_df.empty:
        fetcher.export_data(combined_df, output_file, export_format)
        
        # Also save order book separately if available
        if order_book:
            ob_file = output_file.replace(f'.{export_format}', f'_orderbook.json')
            with open(ob_file, 'w') as f:
                # Convert numpy arrays to lists for JSON serialization
                order_book_serializable = {
                    'timestamp': order_book['timestamp'].isoformat(),
                    'bids': [[float(price), float(vol)] for price, vol in order_book['bids']],
                    'asks': [[float(price), float(vol)] for price, vol in order_book['asks']],
                    'spread': float(order_book['spread'])
                }
                json.dump(order_book_serializable, f, indent=2)
            print(f"✓ Order book saved to {ob_file}")
    else:
        print("✗ No data to export")
    
    print(f"\n{'='*60}")
    print("COMPLETED SUCCESSFULLY")
    print(f"{'='*60}\n")


if __name__ == "__main__":
    main()
