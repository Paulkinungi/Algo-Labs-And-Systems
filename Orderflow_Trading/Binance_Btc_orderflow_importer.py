import asyncio
import websockets
import json
from datetime import datetime
from collections import defaultdict
import pandas as pd

class OrderflowDataCollector:
    """
    Collects comprehensive orderflow data from Binance WebSocket
    - Bid/Ask volume at each price level (strike level)
    - Delta calculations per candle
    - All critical orderflow metrics
    """
    
    def __init__(self, symbol='BTCUSDT', timeframe='15m'):
        self.symbol = symbol.lower()
        self.timeframe = timeframe
        self.base_url = "wss://stream.binance.com:9443/ws"
        
        # Current candle data
        self.current_candle = {
            'open_time': None,
            'close_time': None,
            'trades': [],
            'price_levels': defaultdict(lambda: {
                'bid_volume': 0,      # Aggressive buy volume (market buys)
                'ask_volume': 0,      # Aggressive sell volume (market sells)
                'bid_trades': 0,      # Number of aggressive buy trades
                'ask_trades': 0,      # Number of aggressive sell trades
                'bid_sizes': [],      # Individual buy trade sizes
                'ask_sizes': []       # Individual sell trade sizes
            })
        }
        
        # Historical candles for pattern analysis
        self.candle_history = []
        
        # Price rounding (tick size)
        self.tick_size = self.get_tick_size()
        
    def get_tick_size(self):
        """Determine tick size based on price range"""
        # For BTC: round to $1 increments for footprint
        # Adjust based on your needs
        return 1.0
    
    def get_stream_url(self):
        """Generate WebSocket stream URL"""
        return f"{self.base_url}/{self.symbol}@trade/{self.symbol}@kline_{self.timeframe}"
    
    def round_to_strike(self, price):
        """Round price to nearest strike level"""
        return round(price / self.tick_size) * self.tick_size
    
    def process_trade(self, trade_data):
        """
        Process individual trade and update price level data
        
        Trade data structure:
        - 's': symbol
        - 'p': price
        - 'q': quantity
        - 'm': is_buyer_maker (True = sell aggressor, False = buy aggressor)
        - 'T': trade time
        """
        price = float(trade_data['p'])
        quantity = float(trade_data['q'])
        is_buyer_maker = trade_data['m']  # True = seller aggressive, False = buyer aggressive
        timestamp = trade_data['T']
        
        # Round to strike level
        strike_level = self.round_to_strike(price)
        
        # Store raw trade
        self.current_candle['trades'].append({
            'price': price,
            'quantity': quantity,
            'timestamp': timestamp,
            'is_sell_aggressor': is_buyer_maker
        })
        
        # Update strike level data
        level_data = self.current_candle['price_levels'][strike_level]
        
        if is_buyer_maker:  # Aggressive SELL (seller hit the bid)
            level_data['ask_volume'] += quantity
            level_data['ask_trades'] += 1
            level_data['ask_sizes'].append(quantity)
        else:  # Aggressive BUY (buyer lifted the ask)
            level_data['bid_volume'] += quantity
            level_data['bid_trades'] += 1
            level_data['bid_sizes'].append(quantity)
    
    def calculate_orderflow_metrics(self):
        """
        Calculate comprehensive orderflow metrics on candle close
        """
        if not self.current_candle['trades']:
            return None
        
        trades = self.current_candle['trades']
        price_levels = self.current_candle['price_levels']
        
        # ===== PRICE ACTION =====
        prices = [t['price'] for t in trades]
        open_price = prices[0]
        close_price = prices[-1]
        high_price = max(prices)
        low_price = min(prices)
        price_range = high_price - low_price
        
        # ===== VOLUME METRICS =====
        total_bid_volume = sum(t['quantity'] for t in trades if not t['is_sell_aggressor'])
        total_ask_volume = sum(t['quantity'] for t in trades if t['is_sell_aggressor'])
        total_volume = total_bid_volume + total_ask_volume
        
        # ===== DELTA CALCULATIONS =====
        delta = total_bid_volume - total_ask_volume
        delta_percent = (delta / total_volume * 100) if total_volume > 0 else 0
        
        # Cumulative delta throughout candle
        cumulative_delta = 0
        delta_sequence = []
        for trade in trades:
            if trade['is_sell_aggressor']:
                cumulative_delta -= trade['quantity']
            else:
                cumulative_delta += trade['quantity']
            delta_sequence.append(cumulative_delta)
        
        min_cumulative_delta = min(delta_sequence) if delta_sequence else 0
        max_cumulative_delta = max(delta_sequence) if delta_sequence else 0
        delta_swing = max_cumulative_delta - min_cumulative_delta
        
        # ===== TRADE COUNT ANALYSIS =====
        total_trades = len(trades)
        buy_trades = sum(1 for t in trades if not t['is_sell_aggressor'])
        sell_trades = sum(1 for t in trades if t['is_sell_aggressor'])
        
        # ===== PRICE LEVEL (STRIKE) ANALYSIS =====
        strike_data = []
        for strike, data in price_levels.items():
            strike_data.append({
                'strike': strike,
                'bid_volume': round(data['bid_volume'], 8),
                'ask_volume': round(data['ask_volume'], 8),
                'bid_trades': data['bid_trades'],
                'ask_trades': data['ask_trades'],
                'total_volume': round(data['bid_volume'] + data['ask_volume'], 8),
                'delta': round(data['bid_volume'] - data['ask_volume'], 8),
                'imbalance': round(data['bid_volume'] / data['ask_volume'], 2) if data['ask_volume'] > 0 else 999.99,
                'avg_bid_size': round(sum(data['bid_sizes']) / len(data['bid_sizes']), 4) if data['bid_sizes'] else 0,
                'avg_ask_size': round(sum(data['ask_sizes']) / len(data['ask_sizes']), 4) if data['ask_sizes'] else 0
            })
        
        # Sort by strike price
        strike_data.sort(key=lambda x: x['strike'], reverse=True)
        
        # ===== KEY LEVELS =====
        # Point of Control (POC) - strike with highest volume
        poc = max(strike_data, key=lambda x: x['total_volume']) if strike_data else None
        
        # Value Area (strikes with 70% of volume)
        sorted_by_volume = sorted(strike_data, key=lambda x: x['total_volume'], reverse=True)
        cumulative_volume = 0
        value_area_strikes = []
        for strike in sorted_by_volume:
            cumulative_volume += strike['total_volume']
            value_area_strikes.append(strike['strike'])
            if cumulative_volume >= total_volume * 0.70:
                break
        
        value_area_high = max(value_area_strikes) if value_area_strikes else None
        value_area_low = min(value_area_strikes) if value_area_strikes else None
        
        # VWAP
        vwap = sum(t['price'] * t['quantity'] for t in trades) / total_volume if total_volume > 0 else 0
        
        # ===== ABSORPTION DETECTION METRICS =====
        total_strikes = len(strike_data)
        bid_zero_strikes = sum(1 for s in strike_data if s['bid_volume'] == 0)
        ask_zero_strikes = sum(1 for s in strike_data if s['ask_volume'] == 0)
        
        # Average volumes for comparison
        avg_bid_volume = sum(s['bid_volume'] for s in strike_data) / total_strikes if total_strikes > 0 else 0
        avg_ask_volume = sum(s['ask_volume'] for s in strike_data) / total_strikes if total_strikes > 0 else 0
        
        # Strikes with minimal volume (< 5% of opposite side average)
        bid_minimal_strikes = sum(1 for s in strike_data if s['bid_volume'] < avg_ask_volume * 0.05)
        ask_minimal_strikes = sum(1 for s in strike_data if s['ask_volume'] < avg_bid_volume * 0.05)
        
        # ===== ORDERFLOW METRICS PACKAGE =====
        orderflow_data = {
            # Timestamp
            'timestamp': datetime.fromtimestamp(self.current_candle['close_time'] / 1000).isoformat(),
            'open_time': self.current_candle['open_time'],
            'close_time': self.current_candle['close_time'],
            'symbol': self.symbol.upper(),
            
            # OHLC
            'open': round(open_price, 2),
            'high': round(high_price, 2),
            'low': round(low_price, 2),
            'close': round(close_price, 2),
            'range': round(price_range, 2),
            'is_bullish': close_price > open_price,
            'is_bearish': close_price < open_price,
            
            # Volume
            'total_volume': round(total_volume, 8),
            'bid_volume': round(total_bid_volume, 8),
            'ask_volume': round(total_ask_volume, 8),
            'volume_imbalance': round(total_bid_volume / total_ask_volume, 2) if total_ask_volume > 0 else 999.99,
            
            # Delta
            'delta': round(delta, 8),
            'delta_percent': round(delta_percent, 2),
            'cumulative_delta_min': round(min_cumulative_delta, 8),
            'cumulative_delta_max': round(max_cumulative_delta, 8),
            'delta_swing': round(delta_swing, 8),
            
            # Trade Counts
            'total_trades': total_trades,
            'buy_trades': buy_trades,
            'sell_trades': sell_trades,
            'trade_ratio': round(buy_trades / sell_trades, 2) if sell_trades > 0 else 999.99,
            
            # Key Levels
            'vwap': round(vwap, 2),
            'poc_strike': round(poc['strike'], 2) if poc else None,
            'poc_volume': round(poc['total_volume'], 8) if poc else None,
            'value_area_high': round(value_area_high, 2) if value_area_high else None,
            'value_area_low': round(value_area_low, 2) if value_area_low else None,
            
            # Strike Level Data (for absorption analysis)
            'strike_levels': strike_data,
            'total_strikes': total_strikes,
            'bid_zero_strikes': bid_zero_strikes,
            'ask_zero_strikes': ask_zero_strikes,
            'bid_minimal_strikes': bid_minimal_strikes,
            'ask_minimal_strikes': ask_minimal_strikes,
            'avg_bid_volume_per_strike': round(avg_bid_volume, 8),
            'avg_ask_volume_per_strike': round(avg_ask_volume, 8),
            
            # Absorption indicators
            'bid_weak_ratio': round((bid_zero_strikes + bid_minimal_strikes) / total_strikes, 3) if total_strikes > 0 else 0,
            'ask_weak_ratio': round((ask_zero_strikes + ask_minimal_strikes) / total_strikes, 3) if total_strikes > 0 else 0
        }
        
        return orderflow_data
    
    def display_orderflow_data(self, data):
        """Display orderflow data in readable format"""
        print(f"\n{'='*100}")
        print(f"📊 ORDERFLOW DATA: {data['symbol']} | {data['timestamp']}")
        print(f"{'='*100}")
        
        print(f"\n💹 PRICE ACTION:")
        print(f"  OHLC: {data['open']:.2f} / {data['high']:.2f} / {data['low']:.2f} / {data['close']:.2f}")
        print(f"  Direction: {'BULLISH ↗' if data['is_bullish'] else 'BEARISH ↘'}")
        print(f"  Range: ${data['range']:.2f}")
        
        print(f"\n📈 VOLUME ANALYSIS:")
        print(f"  Total Volume: {data['total_volume']:.4f} BTC")
        print(f"  Bid Volume: {data['bid_volume']:.4f} ({data['bid_volume']/data['total_volume']*100:.1f}%)")
        print(f"  Ask Volume: {data['ask_volume']:.4f} ({data['ask_volume']/data['total_volume']*100:.1f}%)")
        print(f"  Volume Imbalance: {data['volume_imbalance']:.2f}x")
        
        print(f"\n⚖️  DELTA METRICS:")
        print(f"  Delta: {data['delta']:.4f} ({data['delta_percent']:.1f}%)")
        print(f"  Cumulative Delta Range: [{data['cumulative_delta_min']:.2f}, {data['cumulative_delta_max']:.2f}]")
        print(f"  Delta Swing: {data['delta_swing']:.4f}")
        
        print(f"\n🔢 TRADE ANALYSIS:")
        print(f"  Total Trades: {data['total_trades']}")
        print(f"  Buy Trades: {data['buy_trades']} ({data['buy_trades']/data['total_trades']*100:.1f}%)")
        print(f"  Sell Trades: {data['sell_trades']} ({data['sell_trades']/data['total_trades']*100:.1f}%)")
        
        print(f"\n🎯 KEY LEVELS:")
        print(f"  VWAP: ${data['vwap']:.2f}")
        print(f"  POC (Point of Control): ${data['poc_strike']:.2f} | Volume: {data['poc_volume']:.4f}")
        print(f"  Value Area: ${data['value_area_low']:.2f} - ${data['value_area_high']:.2f}")
        
        print(f"\n📍 STRIKE LEVEL SUMMARY:")
        print(f"  Total Strikes: {data['total_strikes']}")
        print(f"  Bid Zero Strikes: {data['bid_zero_strikes']}")
        print(f"  Ask Zero Strikes: {data['ask_zero_strikes']}")
        print(f"  Bid Weak Ratio: {data['bid_weak_ratio']:.1%}")
        print(f"  Ask Weak Ratio: {data['ask_weak_ratio']:.1%}")
        
        print(f"\n🎲 TOP 10 STRIKE LEVELS BY VOLUME:")
        for i, level in enumerate(data['strike_levels'][:10], 1):
            print(f"  {i}. ${level['strike']:.2f} | "
                  f"Bid: {level['bid_volume']:.4f} ({level['bid_trades']}) | "
                  f"Ask: {level['ask_volume']:.4f} ({level['ask_trades']}) | "
                  f"Δ: {level['delta']:.4f}")
        
        print(f"{'='*100}\n")
    
    def reset_candle(self):
        """Reset candle data for new period"""
        self.current_candle = {
            'open_time': None,
            'close_time': None,
            'trades': [],
            'price_levels': defaultdict(lambda: {
                'bid_volume': 0,
                'ask_volume': 0,
                'bid_trades': 0,
                'ask_trades': 0,
                'bid_sizes': [],
                'ask_sizes': []
            })
        }
    
    def export_to_csv(self, data, filename='orderflow_data.csv'):
        """Export orderflow data to CSV"""
        # Flatten data for CSV
        export_data = {k: v for k, v in data.items() if k != 'strike_levels'}
        
        df = pd.DataFrame([export_data])
        
        # Append to CSV
        try:
            existing_df = pd.read_csv(filename)
            df = pd.concat([existing_df, df], ignore_index=True)
        except FileNotFoundError:
            pass
        
        df.to_csv(filename, index=False)
        print(f"📁 Data exported to {filename}")
    
    async def process_message(self, message):
        """Process WebSocket messages"""
        data = json.loads(message)
        
        # Process trade data
        if 'e' in data and data['e'] == 'trade':
            self.process_trade(data)
        
        # Process kline data (candle)
        elif 'e' in data and data['e'] == 'kline':
            kline = data['k']
            
            # Set candle timing
            if self.current_candle['open_time'] is None:
                self.current_candle['open_time'] = kline['t']
            
            self.current_candle['close_time'] = kline['T']
            
            # On candle close
            if kline['x']:
                print(f"\n⏰ Candle closed at {datetime.fromtimestamp(kline['T']/1000)}")
                
                # Calculate and display metrics
                orderflow_data = self.calculate_orderflow_metrics()
                
                if orderflow_data:
                    # Display data
                    self.display_orderflow_data(orderflow_data)
                    
                    # Store in history
                    self.candle_history.append(orderflow_data)
                    
                    # Export to CSV
                    self.export_to_csv(orderflow_data)
                    
                    # Return data for absorption strategy
                    return orderflow_data
                
                # Reset for next candle
                self.reset_candle()
        
        return None
    
    async def connect(self):
        """Connect to Binance WebSocket"""
        url = self.get_stream_url()
        
        print(f"🚀 ORDERFLOW DATA COLLECTOR")
        print(f"{'='*100}")
        print(f"Symbol: {self.symbol.upper()}")
        print(f"Timeframe: {self.timeframe}")
        print(f"Tick Size: ${self.tick_size}")
        print(f"{'='*100}\n")
        print(f"Connecting to Binance...\n")
        
        async with websockets.connect(url) as ws:
            print(f"✓ Connected! Collecting orderflow data...\n")
            
            async for message in ws:
                try:
                    await self.process_message(message)
                except Exception as e:
                    print(f"❌ Error processing message: {e}")
                    continue

async def main():
    """Main entry point"""
    
    # Configuration
    symbol = 'BTCUSDT'  # Change to any symbol
    timeframe = '15m'   # 1m, 5m, 15m, 1h, etc.
    
    collector = OrderflowDataCollector(symbol=symbol, timeframe=timeframe)
    
    try:
        await collector.connect()
    except KeyboardInterrupt:
        print("\n\n🛑 Collector stopped")
        print(f"📊 Total candles collected: {len(collector.candle_history)}")
    except Exception as e:
        print(f"❌ Error: {e}")

if __name__ == "__main__":
    # Required: pip install websockets pandas
    asyncio.run(main())