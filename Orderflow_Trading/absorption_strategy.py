import asyncio
import websockets
import json
from datetime import datetime
from collections import defaultdict, deque
import pandas as pd

class AbsorptionStrategy:
    """
    Absorption Trading Strategy:
    
    BULLISH ABSORPTION:
    - Candle 1: Heavy ask volume (sellers) but many bid strikes with 0 or minimal volume
    - Candle 2: Price moves up (bullish close) despite heavy selling
    - Entry: BUY at candle 2 close
    - SL: Below candle 1 low (absorption candle) + 2% buffer
    - TP: 1:3 R:R
    
    BEARISH ABSORPTION:
    - Candle 1: Heavy bid volume (buyers) but many ask strikes with 0 or minimal volume
    - Candle 2: Price moves down (bearish close) despite heavy buying
    - Entry: SELL at candle 2 close
    - SL: Above candle 1 high (absorption candle) + 2% buffer
    - TP: 1:3 R:R
    """
    
    def __init__(self, symbol='BTCUSDT', timeframe='15m', risk_reward=3.0):
        self.symbol = symbol.lower()
        self.timeframe = timeframe
        self.risk_reward = risk_reward
        self.base_url = "wss://stream.binance.com:9443/ws"
        
        # Candle history (need 2 candles for pattern)
        self.candle_history = deque(maxlen=3)
        
        # Current candle collection
        self.current_candle = self.init_candle_data()
        
        # Active signals
        self.signals = []
        
        # Absorption thresholds
        self.VOLUME_MULTIPLIER = 3.0  # One side must be 3x the other
        self.ZERO_STRIKE_THRESHOLD = 0.3  # 30% of strikes must be zero/minimal
        self.MINIMAL_VOLUME_THRESHOLD = 0.05  # < 5% of opposite side avg
        self.MIN_ZERO_STRIKES = 2  # Minimum strikes with zero volume
        
        # Price rounding
        self.tick_size = 1.0  # $1 for BTC
    
    def init_candle_data(self):
        """Initialize candle data structure"""
        return {
            'open_time': None,
            'close_time': None,
            'trades': [],
            'price_levels': defaultdict(lambda: {
                'bid_volume': 0,
                'ask_volume': 0,
                'bid_trades': 0,
                'ask_trades': 0
            })
        }
    
    def get_stream_url(self):
        """Generate WebSocket URL"""
        return f"{self.base_url}/{self.symbol}@trade/{self.symbol}@kline_{self.timeframe}"
    
    def round_to_strike(self, price):
        """Round price to strike level"""
        return round(price / self.tick_size) * self.tick_size
    
    def process_trade(self, trade_data):
        """Process individual trade"""
        price = float(trade_data['p'])
        quantity = float(trade_data['q'])
        is_buyer_maker = trade_data['m']
        timestamp = trade_data['T']
        
        strike = self.round_to_strike(price)
        
        self.current_candle['trades'].append({
            'price': price,
            'quantity': quantity,
            'timestamp': timestamp,
            'is_sell': is_buyer_maker
        })
        
        level = self.current_candle['price_levels'][strike]
        
        if is_buyer_maker:  # Aggressive sell
            level['ask_volume'] += quantity
            level['ask_trades'] += 1
        else:  # Aggressive buy
            level['bid_volume'] += quantity
            level['bid_trades'] += 1
    
    def calculate_candle_data(self):
        """Calculate candle orderflow data"""
        if not self.current_candle['trades']:
            return None
        
        trades = self.current_candle['trades']
        
        # Price action
        prices = [t['price'] for t in trades]
        open_price = prices[0]
        close_price = prices[-1]
        high_price = max(prices)
        low_price = min(prices)
        
        # Volumes
        bid_volume = sum(t['quantity'] for t in trades if not t['is_sell'])
        ask_volume = sum(t['quantity'] for t in trades if t['is_sell'])
        total_volume = bid_volume + ask_volume
        
        # Delta
        delta = bid_volume - ask_volume
        
        # Strike levels
        strike_levels = []
        for strike, data in self.current_candle['price_levels'].items():
            strike_levels.append({
                'strike': strike,
                'bid_volume': data['bid_volume'],
                'ask_volume': data['ask_volume'],
                'bid_trades': data['bid_trades'],
                'ask_trades': data['ask_trades']
            })
        
        strike_levels.sort(key=lambda x: x['strike'], reverse=True)
        
        # Absorption detection
        absorption = self.detect_absorption(strike_levels, bid_volume, ask_volume)
        
        return {
            'timestamp': datetime.fromtimestamp(self.current_candle['close_time'] / 1000).isoformat(),
            'open': open_price,
            'high': high_price,
            'low': low_price,
            'close': close_price,
            'is_bullish': close_price > open_price,
            'is_bearish': close_price < open_price,
            'bid_volume': bid_volume,
            'ask_volume': ask_volume,
            'total_volume': total_volume,
            'delta': delta,
            'strike_levels': strike_levels,
            'absorption': absorption
        }
    
    def detect_absorption(self, strike_levels, bid_volume, ask_volume):
        """
        Detect absorption patterns
        
        Returns:
        - bullish_absorption: Heavy selling absorbed
        - bearish_absorption: Heavy buying absorbed
        """
        if not strike_levels:
            return {
                'bullish_absorption': False,
                'bearish_absorption': False,
                'details': {}
            }
        
        total_strikes = len(strike_levels)
        
        # Count zero volume strikes
        bid_zero = sum(1 for s in strike_levels if s['bid_volume'] == 0)
        ask_zero = sum(1 for s in strike_levels if s['ask_volume'] == 0)
        
        # Calculate averages
        avg_bid = sum(s['bid_volume'] for s in strike_levels) / total_strikes
        avg_ask = sum(s['ask_volume'] for s in strike_levels) / total_strikes
        
        # Count minimal volume strikes
        bid_minimal = sum(1 for s in strike_levels 
                         if s['bid_volume'] < avg_ask * self.MINIMAL_VOLUME_THRESHOLD)
        ask_minimal = sum(1 for s in strike_levels 
                         if s['ask_volume'] < avg_bid * self.MINIMAL_VOLUME_THRESHOLD)
        
        # Weak ratios
        bid_weak_ratio = (bid_zero + bid_minimal) / total_strikes
        ask_weak_ratio = (ask_zero + ask_minimal) / total_strikes
        
        # BULLISH ABSORPTION CHECK
        # Heavy ask volume (sellers) + weak/zero bid strikes
        bullish_conditions = [
            ask_volume > bid_volume * self.VOLUME_MULTIPLIER,  # 3x more sellers
            bid_weak_ratio >= self.ZERO_STRIKE_THRESHOLD,  # 30%+ weak bid strikes
            bid_zero >= self.MIN_ZERO_STRIKES  # At least 2 zero bid strikes
        ]
        bullish_absorption = all(bullish_conditions)
        
        # BEARISH ABSORPTION CHECK
        # Heavy bid volume (buyers) + weak/zero ask strikes
        bearish_conditions = [
            bid_volume > ask_volume * self.VOLUME_MULTIPLIER,  # 3x more buyers
            ask_weak_ratio >= self.ZERO_STRIKE_THRESHOLD,  # 30%+ weak ask strikes
            ask_zero >= self.MIN_ZERO_STRIKES  # At least 2 zero ask strikes
        ]
        bearish_absorption = all(bearish_conditions)
        
        return {
            'bullish_absorption': bullish_absorption,
            'bearish_absorption': bearish_absorption,
            'details': {
                'bid_zero_strikes': bid_zero,
                'ask_zero_strikes': ask_zero,
                'bid_weak_ratio': round(bid_weak_ratio, 3),
                'ask_weak_ratio': round(ask_weak_ratio, 3),
                'volume_ratio': round(ask_volume / bid_volume, 2) if bid_volume > 0 else 999.99,
                'bid_volume': round(bid_volume, 4),
                'ask_volume': round(ask_volume, 4)
            }
        }
    
    def check_trade_setup(self):
        """
        Check for valid absorption trade setup
        Requires 2 candles: Setup (absorption) + Confirmation
        """
        if len(self.candle_history) < 2:
            return None
        
        setup_candle = self.candle_history[-2]  # Absorption candle
        conf_candle = self.candle_history[-1]   # Confirmation candle
        
        # BULLISH ABSORPTION SETUP
        if (setup_candle['absorption']['bullish_absorption'] and 
            conf_candle['is_bullish']):
            
            entry = conf_candle['close']
            
            # Stop Loss: Below absorption candle low + 2% buffer
            candle_range = setup_candle['high'] - setup_candle['low']
            buffer = candle_range * 0.02
            stop_loss = setup_candle['low'] - buffer
            
            risk = entry - stop_loss
            take_profit = entry + (risk * self.risk_reward)
            
            return {
                'type': 'BULLISH_ABSORPTION',
                'direction': 'BUY',
                'entry': round(entry, 2),
                'stop_loss': round(stop_loss, 2),
                'take_profit': round(take_profit, 2),
                'risk': round(risk, 2),
                'reward': round(risk * self.risk_reward, 2),
                'risk_pct': round((risk / entry) * 100, 2),
                'reward_pct': round((risk * self.risk_reward / entry) * 100, 2),
                'setup_candle': setup_candle,
                'confirmation_candle': conf_candle,
                'timestamp': datetime.now().isoformat()
            }
        
        # BEARISH ABSORPTION SETUP
        elif (setup_candle['absorption']['bearish_absorption'] and 
              conf_candle['is_bearish']):
            
            entry = conf_candle['close']
            
            # Stop Loss: Above absorption candle high + 2% buffer
            candle_range = setup_candle['high'] - setup_candle['low']
            buffer = candle_range * 0.02
            stop_loss = setup_candle['high'] + buffer
            
            risk = stop_loss - entry
            take_profit = entry - (risk * self.risk_reward)
            
            return {
                'type': 'BEARISH_ABSORPTION',
                'direction': 'SELL',
                'entry': round(entry, 2),
                'stop_loss': round(stop_loss, 2),
                'take_profit': round(take_profit, 2),
                'risk': round(risk, 2),
                'reward': round(risk * self.risk_reward, 2),
                'risk_pct': round((risk / entry) * 100, 2),
                'reward_pct': round((risk * self.risk_reward / entry) * 100, 2),
                'setup_candle': setup_candle,
                'confirmation_candle': conf_candle,
                'timestamp': datetime.now().isoformat()
            }
        
        return None
    
    def display_signal(self, signal):
        """Display trade signal"""
        print(f"\n{'='*100}")
        print(f"🎯 ABSORPTION TRADE SIGNAL")
        print(f"{'='*100}")
        print(f"Type: {signal['type']}")
        print(f"Direction: {signal['direction']}")
        print(f"Time: {signal['timestamp']}")
        
        print(f"\n💹 TRADE PARAMETERS:")
        print(f"  Entry: ${signal['entry']:.2f}")
        print(f"  Stop Loss: ${signal['stop_loss']:.2f} (-{signal['risk_pct']:.2f}%)")
        print(f"  Take Profit: ${signal['take_profit']:.2f} (+{signal['reward_pct']:.2f}%)")
        print(f"  Risk: ${signal['risk']:.2f}")
        print(f"  Reward: ${signal['reward']:.2f}")
        print(f"  R:R = 1:{self.risk_reward}")
        
        setup = signal['setup_candle']
        conf = signal['confirmation_candle']
        
        print(f"\n📊 SETUP CANDLE (Absorption):")
        print(f"  Time: {setup['timestamp']}")
        print(f"  OHLC: {setup['open']:.2f} / {setup['high']:.2f} / {setup['low']:.2f} / {setup['close']:.2f}")
        print(f"  Bid Volume: {setup['bid_volume']:.4f}")
        print(f"  Ask Volume: {setup['ask_volume']:.4f}")
        print(f"  Delta: {setup['delta']:.4f}")
        
        details = setup['absorption']['details']
        print(f"\n🔍 ABSORPTION DETAILS:")
        print(f"  Bid Zero Strikes: {details['bid_zero_strikes']}")
        print(f"  Ask Zero Strikes: {details['ask_zero_strikes']}")
        print(f"  Bid Weak Ratio: {details['bid_weak_ratio']:.1%}")
        print(f"  Ask Weak Ratio: {details['ask_weak_ratio']:.1%}")
        print(f"  Volume Ratio: {details['volume_ratio']:.2f}x")
        
        print(f"\n✅ CONFIRMATION CANDLE:")
        print(f"  Time: {conf['timestamp']}")
        print(f"  OHLC: {conf['open']:.2f} / {conf['high']:.2f} / {conf['low']:.2f} / {conf['close']:.2f}")
        print(f"  Direction: {'BULLISH ↗' if conf['is_bullish'] else 'BEARISH ↘'}")
        print(f"  Delta: {conf['delta']:.4f}")
        
        print(f"\n💡 STOP LOSS LOGIC:")
        if signal['direction'] == 'BUY':
            print(f"  ✓ Placed below absorption candle low: ${setup['low']:.2f}")
            print(f"  ✓ Buffer: 2% of candle range = ${signal['stop_loss'] - setup['low']:.2f}")
            print(f"  ✓ Final SL: ${signal['stop_loss']:.2f}")
            print(f"  ✓ Logic: If price breaks below, absorption failed")
        else:
            print(f"  ✓ Placed above absorption candle high: ${setup['high']:.2f}")
            print(f"  ✓ Buffer: 2% of candle range = ${signal['stop_loss'] - setup['high']:.2f}")
            print(f"  ✓ Final SL: ${signal['stop_loss']:.2f}")
            print(f"  ✓ Logic: If price breaks above, absorption failed")
        
        print(f"\n⚠️  TRADE EXECUTION:")
        print(f"  1. Enter {signal['direction']} at ${signal['entry']:.2f}")
        print(f"  2. Place stop loss at ${signal['stop_loss']:.2f}")
        print(f"  3. Set take profit at ${signal['take_profit']:.2f}")
        print(f"  4. Position size based on ${signal['risk']:.2f} risk")
        print(f"  5. Move SL to breakeven at 1:1 R:R")
        print(f"  6. Consider taking 50% profit at 1:1.5 R:R")
        
        print(f"{'='*100}\n")
    
    def reset_candle(self):
        """Reset current candle"""
        self.current_candle = self.init_candle_data()
    
    async def process_message(self, message):
        """Process WebSocket messages"""
        data = json.loads(message)
        
        if 'e' in data and data['e'] == 'trade':
            self.process_trade(data)
        
        elif 'e' in data and data['e'] == 'kline':
            kline = data['k']
            
            if self.current_candle['open_time'] is None:
                self.current_candle['open_time'] = kline['t']
            
            self.current_candle['close_time'] = kline['T']
            
            # On candle close
            if kline['x']:
                print(f"\n⏰ Candle closed: {datetime.fromtimestamp(kline['T']/1000)}")
                
                candle_data = self.calculate_candle_data()
                
                if candle_data:
                    # Add to history
                    self.candle_history.append(candle_data)
                    
                    # Display absorption detection
                    if candle_data['absorption']['bullish_absorption']:
                        print(f"🔵 BULLISH ABSORPTION DETECTED")
                        details = candle_data['absorption']['details']
                        print(f"   Ask Volume: {details['ask_volume']:.4f} | Bid Volume: {details['bid_volume']:.4f}")
                        print(f"   Bid Zero Strikes: {details['bid_zero_strikes']}")
                        print(f"   Waiting for confirmation candle...")
                    
                    if candle_data['absorption']['bearish_absorption']:
                        print(f"🔴 BEARISH ABSORPTION DETECTED")
                        details = candle_data['absorption']['details']
                        print(f"   Bid Volume: {details['bid_volume']:.4f} | Ask Volume: {details['ask_volume']:.4f}")
                        print(f"   Ask Zero Strikes: {details['ask_zero_strikes']}")
                        print(f"   Waiting for confirmation candle...")
                    
                    # Check for trade setup
                    signal = self.check_trade_setup()
                    
                    if signal:
                        self.display_signal(signal)
                        self.signals.append(signal)
                        
                        # Export signal
                        self.export_signal(signal)
                
                self.reset_candle()
    
    def export_signal(self, signal, filename='absorption_signals.json'):
        """Export signal to JSON"""
        try:
            with open(filename, 'r') as f:
                signals = json.load(f)
        except FileNotFoundError:
            signals = []
        
        signals.append(signal)
        
        with open(filename, 'w') as f:
            json.dump(signals, f, indent=2)
        
        print(f"📁 Signal exported to {filename}")
    
    async def connect(self):
        """Connect to Binance"""
        url = self.get_stream_url()
        
        print(f"🚀 ABSORPTION STRATEGY TRADING SYSTEM")
        print(f"{'='*100}")
        print(f"Symbol: {self.symbol.upper()}")
        print(f"Timeframe: {self.timeframe}")
        print(f"Risk:Reward: 1:{self.risk_reward}")
        print(f"\n📖 STRATEGY:")
        print(f"  BULLISH: Heavy selling + zero bid strikes → Price rises → BUY")
        print(f"  BEARISH: Heavy buying + zero ask strikes → Price falls → SELL")
        print(f"\n⚙️  THRESHOLDS:")
        print(f"  Volume Multiplier: {self.VOLUME_MULTIPLIER}x")
        print(f"  Zero Strike Threshold: {self.ZERO_STRIKE_THRESHOLD:.0%}")
        print(f"  Min Zero Strikes: {self.MIN_ZERO_STRIKES}")
        print(f"{'='*100}\n")
        print(f"Monitoring for absorption patterns...\n")
        
        async with websockets.connect(url) as ws:
            print(f"✓ Connected to Binance\n")
            
            async for message in ws:
                try:
                    await self.process_message(message)
                except Exception as e:
                    print(f"❌ Error: {e}")
                    continue

async def main():
    """Main entry point"""
    
    # Configuration
    symbol = 'BTCUSDT'
    timeframe = '15m'
    risk_reward = 3.0
    
    strategy = AbsorptionStrategy(
        symbol=symbol,
        timeframe=timeframe,
        risk_reward=risk_reward
    )
    
    try:
        await strategy.connect()
    except KeyboardInterrupt:
        print(f"\n\n🛑 Strategy stopped")
        print(f"📊 Total signals generated: {len(strategy.signals)}")
    except Exception as e:
        print(f"❌ Error: {e}")

if __name__ == "__main__":
    # Required: pip install websockets pandas
    asyncio.run(main())