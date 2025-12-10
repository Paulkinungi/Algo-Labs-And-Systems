import asyncio
import websockets
import json
from datetime import datetime
from collections import defaultdict, deque
import pandas as pd
import requests
import hmac
import hashlib
import time

class BybitAbsorptionTrader:
    """
    Absorption Trading System for Bybit
    - No geographic restrictions
    - Works globally
    - Simple testnet setup
    """
    
    def __init__(self, api_key, api_secret, symbol='BTCUSDT', timeframe='15', 
                 risk_reward=3.0, position_size_usd=100, mode='PAPER', use_testnet=True):
        
        self.api_key = api_key
        self.api_secret = api_secret
        self.symbol = symbol
        self.timeframe = timeframe  # in minutes
        self.risk_reward = risk_reward
        self.position_size_usd = position_size_usd
        self.mode = mode
        self.use_testnet = use_testnet
        
        # Set endpoints
        if use_testnet:
            self.api_url = "https://api-testnet.bybit.com"
            self.ws_url = "wss://stream-testnet.bybit.com/v5/public/linear"
            print(f"🧪 Using Bybit TESTNET (fake funds)")
        else:
            self.api_url = "https://api.bybit.com"
            self.ws_url = "wss://stream.bybit.com/v5/public/linear"
            print(f"💰 Using Bybit MAINNET (real funds)")
        
        # Trading state
        self.open_positions = {}
        self.closed_trades = []
        self.total_trades = 0
        self.winning_trades = 0
        self.losing_trades = 0
        self.total_pnl = 0.0
        
        # Comparison logging
        self.comparison_log = []
        self.enable_comparison_logging = True
        
        # Candle data
        self.candle_history = deque(maxlen=3)
        self.current_candle = self.init_candle_data()
        
        # Absorption thresholds
        self.VOLUME_MULTIPLIER = 3.0
        self.ZERO_STRIKE_THRESHOLD = 0.3
        self.MINIMAL_VOLUME_THRESHOLD = 0.05
        self.MIN_ZERO_STRIKES = 2
        self.tick_size = 1.0
        
        # Performance tracking
        self.trades_processed = 0
        self.last_price = 0
        
        print(f"\n{'='*100}")
        print(f"🤖 BYBIT ABSORPTION TRADER - INITIALIZATION")
        print(f"{'='*100}")
        print(f"Trading Mode: {self.mode}")
        print(f"Symbol: {self.symbol}")
        print(f"Timeframe: {self.timeframe} minutes")
        print(f"Position Size: ${self.position_size_usd}")
        print(f"Risk:Reward Ratio: 1:{self.risk_reward}")
        print(f"API Endpoint: {self.api_url}")
        print(f"WebSocket: {self.ws_url}")
        print(f"{'='*100}\n")
        
        # Test connection
        print(f"🔌 Testing API connection...")
        self.test_connection()
    
    def test_connection(self):
        """Test API connection"""
        try:
            print(f"   → Sending ping to {self.api_url}...")
            response = requests.get(f"{self.api_url}/v5/market/time")
            if response.status_code == 200:
                data = response.json()
                server_time = data.get('result', {}).get('timeSecond', 0)
                print(f"   ✅ Connected successfully!")
                print(f"   ✅ Server time: {datetime.fromtimestamp(int(server_time))}")
                print(f"   ✅ Latency: ~{response.elapsed.total_seconds()*1000:.0f}ms")
            else:
                print(f"   ⚠️  API responded with status: {response.status_code}")
        except Exception as e:
            print(f"   ❌ Connection failed: {e}")
    
    def generate_signature(self, params):
        """Generate HMAC signature for Bybit"""
        param_str = '&'.join([f"{k}={v}" for k, v in sorted(params.items())])
        return hmac.new(
            self.api_secret.encode('utf-8'),
            param_str.encode('utf-8'),
            hashlib.sha256
        ).hexdigest()
    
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
    
    def round_to_strike(self, price):
        """Round price to strike level"""
        return round(price / self.tick_size) * self.tick_size
    
    def process_trade(self, trade_data):
        """Process individual trade"""
        price = float(trade_data['p'])
        quantity = float(trade_data['v'])
        is_sell = trade_data['S'] == 'Sell'
        timestamp = int(trade_data['T'])
        
        self.trades_processed += 1
        self.last_price = price
        
        # Show trade flow every 50 trades
        if self.trades_processed % 50 == 0:
            direction = "🔴 SELL" if is_sell else "🟢 BUY"
            print(f"   💱 Trade #{self.trades_processed}: {direction} {quantity:.4f} @ ${price:.2f}")
        
        strike = self.round_to_strike(price)
        
        self.current_candle['trades'].append({
            'price': price,
            'quantity': quantity,
            'timestamp': timestamp,
            'is_sell': is_sell
        })
        
        level = self.current_candle['price_levels'][strike]
        
        if is_sell:
            level['ask_volume'] += quantity
            level['ask_trades'] += 1
        else:
            level['bid_volume'] += quantity
            level['bid_trades'] += 1
    
    def calculate_candle_data(self):
        """Calculate candle orderflow data"""
        if not self.current_candle['trades']:
            print("   ⚠️  No trades in current candle, skipping...")
            return None
        
        trades = self.current_candle['trades']
        
        print(f"\n{'─'*100}")
        print(f"📊 CALCULATING CANDLE ORDERFLOW DATA")
        print(f"{'─'*100}")
        print(f"Total trades processed: {len(trades)}")
        
        prices = [t['price'] for t in trades]
        open_price = prices[0]
        close_price = prices[-1]
        high_price = max(prices)
        low_price = min(prices)
        
        print(f"Price action: O=${open_price:.2f} → H=${high_price:.2f} → L=${low_price:.2f} → C=${close_price:.2f}")
        print(f"Candle range: ${high_price - low_price:.2f}")
        
        bid_volume = sum(t['quantity'] for t in trades if not t['is_sell'])
        ask_volume = sum(t['quantity'] for t in trades if t['is_sell'])
        
        delta = bid_volume - ask_volume
        
        print(f"Volume breakdown:")
        print(f"  🟢 Buy volume (bids): {bid_volume:.4f}")
        print(f"  🔴 Sell volume (asks): {ask_volume:.4f}")
        print(f"  📊 Delta: {delta:+.4f}")
        print(f"  📈 Volume ratio: {ask_volume/bid_volume:.2f}:1" if bid_volume > 0 else "  📈 Volume ratio: N/A")
        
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
        
        print(f"Strike levels analyzed: {len(strike_levels)}")
        
        # Count zero strikes
        bid_zero = sum(1 for s in strike_levels if s['bid_volume'] == 0)
        ask_zero = sum(1 for s in strike_levels if s['ask_volume'] == 0)
        print(f"Zero strikes: {bid_zero} bids, {ask_zero} asks")
        
        print(f"{'─'*100}")
        print(f"🔍 Running absorption detection algorithm...")
        
        absorption = self.detect_absorption(strike_levels, bid_volume, ask_volume)
        
        candle_data = {
            'timestamp': datetime.fromtimestamp(self.current_candle['close_time'] / 1000).isoformat(),
            'open': open_price,
            'high': high_price,
            'low': low_price,
            'close': close_price,
            'is_bullish': close_price > open_price,
            'is_bearish': close_price < open_price,
            'bid_volume': bid_volume,
            'ask_volume': ask_volume,
            'delta': delta,
            'total_trades': len(trades),
            'strike_levels': strike_levels,
            'absorption': absorption
        }
        
        # Log for comparison
        if self.enable_comparison_logging:
            self.log_candle_comparison(candle_data)
        
        return candle_data
    
    def detect_absorption(self, strike_levels, bid_volume, ask_volume):
        """Detect absorption patterns"""
        if not strike_levels:
            print("   ⚠️  No strike levels to analyze")
            return {
                'bullish_absorption': False,
                'bearish_absorption': False,
                'details': {}
            }
        
        print(f"\n🔬 ABSORPTION ANALYSIS:")
        
        total_strikes = len(strike_levels)
        bid_zero = sum(1 for s in strike_levels if s['bid_volume'] == 0)
        ask_zero = sum(1 for s in strike_levels if s['ask_volume'] == 0)
        
        print(f"   Total strikes: {total_strikes}")
        print(f"   Bid zero strikes: {bid_zero} ({bid_zero/total_strikes*100:.1f}%)")
        print(f"   Ask zero strikes: {ask_zero} ({ask_zero/total_strikes*100:.1f}%)")
        
        avg_bid = sum(s['bid_volume'] for s in strike_levels) / total_strikes
        avg_ask = sum(s['ask_volume'] for s in strike_levels) / total_strikes
        
        bid_minimal = sum(1 for s in strike_levels 
                         if s['bid_volume'] < avg_ask * self.MINIMAL_VOLUME_THRESHOLD)
        ask_minimal = sum(1 for s in strike_levels 
                         if s['ask_volume'] < avg_bid * self.MINIMAL_VOLUME_THRESHOLD)
        
        bid_weak_ratio = (bid_zero + bid_minimal) / total_strikes
        ask_weak_ratio = (ask_zero + ask_minimal) / total_strikes
        
        print(f"   Bid weak strikes: {bid_zero + bid_minimal} ({bid_weak_ratio*100:.1f}%)")
        print(f"   Ask weak strikes: {ask_zero + ask_minimal} ({ask_weak_ratio*100:.1f}%)")
        
        # Calculate volume ratio
        volume_ratio_bull = ask_volume / bid_volume if bid_volume > 0 else 999
        volume_ratio_bear = bid_volume / ask_volume if ask_volume > 0 else 999
        
        print(f"\n🎯 CHECKING BULLISH ABSORPTION:")
        bullish_conditions = [
            ask_volume > bid_volume * self.VOLUME_MULTIPLIER,
            bid_weak_ratio >= self.ZERO_STRIKE_THRESHOLD,
            bid_zero >= self.MIN_ZERO_STRIKES
        ]
        
        print(f"   ➊ Volume dominance (ask > bid × {self.VOLUME_MULTIPLIER}): {'✅' if bullish_conditions[0] else '❌'} (ratio: {volume_ratio_bull:.2f})")
        print(f"   ➋ Bid weak ratio ≥ {self.ZERO_STRIKE_THRESHOLD}: {'✅' if bullish_conditions[1] else '❌'} ({bid_weak_ratio:.3f})")
        print(f"   ➌ Min bid zero strikes ≥ {self.MIN_ZERO_STRIKES}: {'✅' if bullish_conditions[2] else '❌'} ({bid_zero})")
        
        bullish_absorption = all(bullish_conditions)
        
        print(f"\n🎯 CHECKING BEARISH ABSORPTION:")
        bearish_conditions = [
            bid_volume > ask_volume * self.VOLUME_MULTIPLIER,
            ask_weak_ratio >= self.ZERO_STRIKE_THRESHOLD,
            ask_zero >= self.MIN_ZERO_STRIKES
        ]
        
        print(f"   ➊ Volume dominance (bid > ask × {self.VOLUME_MULTIPLIER}): {'✅' if bearish_conditions[0] else '❌'} (ratio: {volume_ratio_bear:.2f})")
        print(f"   ➋ Ask weak ratio ≥ {self.ZERO_STRIKE_THRESHOLD}: {'✅' if bearish_conditions[1] else '❌'} ({ask_weak_ratio:.3f})")
        print(f"   ➌ Min ask zero strikes ≥ {self.MIN_ZERO_STRIKES}: {'✅' if bearish_conditions[2] else '❌'} ({ask_zero})")
        
        bearish_absorption = all(bearish_conditions)
        
        if bullish_absorption:
            print(f"\n   🔵 BULLISH ABSORPTION DETECTED! 🔵")
        elif bearish_absorption:
            print(f"\n   🔴 BEARISH ABSORPTION DETECTED! 🔴")
        else:
            print(f"\n   ⚪ No absorption pattern detected")
        
        return {
            'bullish_absorption': bullish_absorption,
            'bearish_absorption': bearish_absorption,
            'details': {
                'bid_zero_strikes': bid_zero,
                'ask_zero_strikes': ask_zero,
                'bid_weak_ratio': round(bid_weak_ratio, 3),
                'ask_weak_ratio': round(ask_weak_ratio, 3),
                'bid_volume': round(bid_volume, 4),
                'ask_volume': round(ask_volume, 4),
                'volume_ratio_bull': round(volume_ratio_bull, 2),
                'volume_ratio_bear': round(volume_ratio_bear, 2),
                'total_strikes': total_strikes
            }
        }
    
    def check_trade_setup(self):
        """Check for valid absorption trade setup"""
        if len(self.candle_history) < 2:
            print(f"   ℹ️  Insufficient candle history ({len(self.candle_history)}/2 required)")
            return None
        
        print(f"\n{'='*100}")
        print(f"🎲 CHECKING FOR TRADE SETUP")
        print(f"{'='*100}")
        
        setup_candle = self.candle_history[-2]
        conf_candle = self.candle_history[-1]
        
        print(f"Setup candle (previous): {setup_candle['timestamp']}")
        print(f"  Absorption: Bullish={setup_candle['absorption']['bullish_absorption']}, Bearish={setup_candle['absorption']['bearish_absorption']}")
        print(f"Confirmation candle (current): {conf_candle['timestamp']}")
        print(f"  Price action: {'Bullish ↗️' if conf_candle['is_bullish'] else 'Bearish ↘️' if conf_candle['is_bearish'] else 'Neutral ⏸️'}")
        
        # BULLISH ABSORPTION
        if (setup_candle['absorption']['bullish_absorption'] and 
            conf_candle['is_bullish']):
            
            print(f"\n✅ BULLISH ABSORPTION SETUP DETECTED!")
            
            entry = conf_candle['close']
            candle_range = setup_candle['high'] - setup_candle['low']
            buffer = candle_range * 0.02
            stop_loss = setup_candle['low'] - buffer
            risk = entry - stop_loss
            take_profit = entry + (risk * self.risk_reward)
            
            print(f"   Entry: ${entry:.2f}")
            print(f"   Stop Loss: ${stop_loss:.2f} (candle low - {buffer:.2f} buffer)")
            print(f"   Take Profit: ${take_profit:.2f}")
            print(f"   Risk: ${risk:.2f}")
            print(f"   Reward: ${risk * self.risk_reward:.2f} (1:{self.risk_reward} R:R)")
            
            return {
                'type': 'BULLISH_ABSORPTION',
                'direction': 'BUY',
                'entry': round(entry, 2),
                'stop_loss': round(stop_loss, 2),
                'take_profit': round(take_profit, 2),
                'risk': round(risk, 2),
                'timestamp': datetime.now().isoformat()
            }
        
        # BEARISH ABSORPTION
        elif (setup_candle['absorption']['bearish_absorption'] and 
              conf_candle['is_bearish']):
            
            print(f"\n✅ BEARISH ABSORPTION SETUP DETECTED!")
            
            entry = conf_candle['close']
            candle_range = setup_candle['high'] - setup_candle['low']
            buffer = candle_range * 0.02
            stop_loss = setup_candle['high'] + buffer
            risk = stop_loss - entry
            take_profit = entry - (risk * self.risk_reward)
            
            print(f"   Entry: ${entry:.2f}")
            print(f"   Stop Loss: ${stop_loss:.2f} (candle high + {buffer:.2f} buffer)")
            print(f"   Take Profit: ${take_profit:.2f}")
            print(f"   Risk: ${risk:.2f}")
            print(f"   Reward: ${risk * self.risk_reward:.2f} (1:{self.risk_reward} R:R)")
            
            return {
                'type': 'BEARISH_ABSORPTION',
                'direction': 'SELL',
                'entry': round(entry, 2),
                'stop_loss': round(stop_loss, 2),
                'take_profit': round(take_profit, 2),
                'risk': round(risk, 2),
                'timestamp': datetime.now().isoformat()
            }
        else:
            print(f"\n⚪ No valid setup detected")
            if setup_candle['absorption']['bullish_absorption']:
                print(f"   → Bullish absorption present but no bullish confirmation candle")
            elif setup_candle['absorption']['bearish_absorption']:
                print(f"   → Bearish absorption present but no bearish confirmation candle")
        
        return None
    
    def execute_trade(self, signal):
        """Execute trade (PAPER or LIVE)"""
        
        print(f"\n{'='*100}")
        print(f"🎯 TRADE EXECUTION ENGINE")
        print(f"{'='*100}")
        print(f"Signal Type: {signal['type']}")
        print(f"Direction: {signal['direction']}")
        print(f"Timestamp: {signal['timestamp']}")
        
        entry = signal['entry']
        stop_loss = signal['stop_loss']
        take_profit = signal['take_profit']
        quantity = self.position_size_usd / entry
        quantity = round(quantity, 3)
        
        print(f"\n📋 ORDER DETAILS:")
        print(f"   Entry Price: ${entry:.2f}")
        print(f"   Stop Loss: ${stop_loss:.2f} (Risk: ${abs(entry - stop_loss):.2f})")
        print(f"   Take Profit: ${take_profit:.2f} (Reward: ${abs(entry - take_profit):.2f})")
        print(f"   Quantity: {quantity} {self.symbol}")
        print(f"   Position Value: ${quantity * entry:.2f}")
        print(f"   Max Risk: ${abs(entry - stop_loss) * quantity:.2f}")
        print(f"   Expected Profit: ${abs(entry - take_profit) * quantity:.2f}")
        
        if self.mode == 'PAPER':
            print(f"\n🧪 PAPER TRADING MODE - Simulating Order...")
            order_id = f"PAPER_{datetime.now().timestamp()}"
            
            position = {
                'order_id': order_id,
                'entry_price': entry,
                'stop_loss': stop_loss,
                'take_profit': take_profit,
                'quantity': quantity,
                'direction': signal['direction'],
                'entry_time': datetime.now().isoformat(),
                'status': 'OPEN',
                'current_pnl': 0.0
            }
            
            self.open_positions[order_id] = position
            
            print(f"\n✅ PAPER TRADE EXECUTED SUCCESSFULLY")
            print(f"   Order ID: {order_id}")
            print(f"   Status: OPEN")
            print(f"   Current P&L: $0.00")
            
        elif self.mode == 'LIVE':
            print(f"\n💰 LIVE TRADING MODE - Placing Real Order...")
            print(f"   ⚠️  This will use real funds!")
            # Add live order execution here
            print(f"   ⚠️  Live trading not yet implemented - switch to PAPER mode")
            return None
            
        print(f"{'='*100}\n")
        
        self.total_trades += 1
        return position
    
    def update_positions(self, current_price):
        """Update open positions"""
        if not self.open_positions:
            return
            
        for order_id, position in list(self.open_positions.items()):
            entry = position['entry_price']
            quantity = position['quantity']
            direction = position['direction']
            
            if direction == 'BUY':
                pnl = (current_price - entry) * quantity
            else:
                pnl = (entry - current_price) * quantity
            
            old_pnl = position['current_pnl']
            position['current_pnl'] = round(pnl, 2)
            
            # Show significant P&L changes
            if abs(pnl - old_pnl) > 5:  # $5 change
                pnl_emoji = '🟢' if pnl > 0 else '🔴'
                print(f"   {pnl_emoji} Position {order_id[-8:]}: P&L ${pnl:+.2f}")
            
            # Check exits (paper mode)
            if self.mode == 'PAPER':
                if direction == 'BUY':
                    if current_price <= position['stop_loss']:
                        print(f"\n   🛑 Stop Loss triggered for {order_id}")
                        self.close_position(order_id, position['stop_loss'], 'STOP_LOSS')
                    elif current_price >= position['take_profit']:
                        print(f"\n   🎯 Take Profit triggered for {order_id}")
                        self.close_position(order_id, position['take_profit'], 'TAKE_PROFIT')
                else:
                    if current_price >= position['stop_loss']:
                        print(f"\n   🛑 Stop Loss triggered for {order_id}")
                        self.close_position(order_id, position['stop_loss'], 'STOP_LOSS')
                    elif current_price <= position['take_profit']:
                        print(f"\n   🎯 Take Profit triggered for {order_id}")
                        self.close_position(order_id, position['take_profit'], 'TAKE_PROFIT')
    
    def close_position(self, order_id, exit_price, reason):
        """Close position"""
        if order_id not in self.open_positions:
            return
        
        position = self.open_positions[order_id]
        entry = position['entry_price']
        quantity = position['quantity']
        direction = position['direction']
        
        if direction == 'BUY':
            pnl = (exit_price - entry) * quantity
        else:
            pnl = (entry - exit_price) * quantity
        
        position['exit_price'] = exit_price
        position['exit_time'] = datetime.now().isoformat()
        position['final_pnl'] = round(pnl, 2)
        position['exit_reason'] = reason
        position['status'] = 'CLOSED'
        
        self.total_pnl += pnl
        if pnl > 0:
            self.winning_trades += 1
        else:
            self.losing_trades += 1
        
        self.closed_trades.append(position)
        del self.open_positions[order_id]
        
        print(f"\n{'='*100}")
        print(f"🔒 POSITION CLOSED - TRADE SUMMARY")
        print(f"{'='*100}")
        print(f"Order ID: {order_id}")
        print(f"Direction: {direction}")
        print(f"Entry: ${entry:.2f}")
        print(f"Exit: ${exit_price:.2f}")
        print(f"Price Change: ${exit_price - entry:+.2f}")
        print(f"Quantity: {quantity}")
        print(f"Exit Reason: {reason}")
        
        pnl_status = '✅ PROFIT' if pnl > 0 else '❌ LOSS'
        pnl_emoji = '🟢' if pnl > 0 else '🔴'
        print(f"\n{pnl_emoji} P&L: ${pnl:+.2f} ({pnl_status})")
        
        if pnl > 0:
            pnl_percent = (pnl / (quantity * entry)) * 100
            print(f"   Return: +{pnl_percent:.2f}%")
        else:
            pnl_percent = (abs(pnl) / (quantity * entry)) * 100
            print(f"   Loss: -{pnl_percent:.2f}%")
        
        print(f"{'='*100}\n")
        
        self.display_performance()
    
    def display_performance(self):
        """Display performance"""
        print(f"\n{'='*100}")
        print(f"📈 PERFORMANCE DASHBOARD")
        print(f"{'='*100}")
        print(f"Total Trades: {self.total_trades}")
        print(f"Winning Trades: {self.winning_trades} 🟢")
        print(f"Losing Trades: {self.losing_trades} 🔴")
        
        if self.total_trades > 0:
            win_rate = (self.winning_trades / self.total_trades) * 100
            print(f"Win Rate: {win_rate:.1f}%")
            
            if self.winning_trades > 0:
                avg_win = sum(t['final_pnl'] for t in self.closed_trades if t['final_pnl'] > 0) / self.winning_trades
                print(f"Average Win: ${avg_win:.2f}")
            
            if self.losing_trades > 0:
                avg_loss = sum(t['final_pnl'] for t in self.closed_trades if t['final_pnl'] < 0) / self.losing_trades
                print(f"Average Loss: ${avg_loss:.2f}")
        
        pnl_color = '🟢' if self.total_pnl > 0 else '🔴' if self.total_pnl < 0 else '⚪'
        print(f"\nTotal P&L: {pnl_color} ${self.total_pnl:+.2f}")
        
        if self.total_pnl > 0:
            print(f"Status: PROFITABLE ✅")
        elif self.total_pnl < 0:
            print(f"Status: DRAWDOWN ⚠️")
        else:
            print(f"Status: BREAK EVEN ⚪")
        
        print(f"{'='*100}\n")
    
    def log_candle_comparison(self, candle_data):
        """Log candle data for comparison analysis"""
        platform = "Bybit-Testnet" if self.use_testnet else "Bybit-Mainnet"
        
        log_entry = {
            'platform': platform,
            'timestamp': candle_data['timestamp'],
            'open': candle_data['open'],
            'high': candle_data['high'],
            'low': candle_data['low'],
            'close': candle_data['close'],
            'bid_volume': candle_data['bid_volume'],
            'ask_volume': candle_data['ask_volume'],
            'delta': candle_data['delta'],
            'total_trades': candle_data['total_trades'],
            'volume_ratio': round(candle_data['ask_volume'] / candle_data['bid_volume'], 2) if candle_data['bid_volume'] > 0 else 0,
            'bullish_absorption': candle_data['absorption']['bullish_absorption'],
            'bearish_absorption': candle_data['absorption']['bearish_absorption'],
            'bid_zero_strikes': candle_data['absorption']['details'].get('bid_zero_strikes', 0),
            'ask_zero_strikes': candle_data['absorption']['details'].get('ask_zero_strikes', 0),
            'bid_weak_ratio': candle_data['absorption']['details'].get('bid_weak_ratio', 0),
            'ask_weak_ratio': candle_data['absorption']['details'].get('ask_weak_ratio', 0),
            'total_strikes': candle_data['absorption']['details'].get('total_strikes', 0)
        }
        
        self.comparison_log.append(log_entry)
        
        # Save to CSV for analysis
        try:
            df = pd.DataFrame([log_entry])
            try:
                existing = pd.read_csv('comparison_log_bybit.csv')
                df = pd.concat([existing, df], ignore_index=True)
            except FileNotFoundError:
                pass
            df.to_csv('comparison_log_bybit.csv', index=False)
        except Exception as e:
            print(f"Error saving comparison log: {e}")
        
        # Print detailed comparison info
        print(f"\n{'='*100}")
        print(f"📊 CANDLE COMPARISON LOG - {platform}")
        print(f"{'='*100}")
        print(f"Time: {candle_data['timestamp']}")
        print(f"Price: O=${candle_data['open']:.2f} H=${candle_data['high']:.2f} L=${candle_data['low']:.2f} C=${candle_data['close']:.2f}")
        print(f"Trades: {candle_data['total_trades']}")
        print(f"Bid Volume: {candle_data['bid_volume']:.4f} | Ask Volume: {candle_data['ask_volume']:.4f}")
        print(f"Delta: {candle_data['delta']:.4f} | Ratio: {log_entry['volume_ratio']:.2f}")
        print(f"Strikes: {log_entry['total_strikes']} total")
        print(f"Bid Zero Strikes: {log_entry['bid_zero_strikes']} ({log_entry['bid_weak_ratio']:.1%} weak)")
        print(f"Ask Zero Strikes: {log_entry['ask_zero_strikes']} ({log_entry['ask_weak_ratio']:.1%} weak)")
        
        if candle_data['absorption']['bullish_absorption']:
            print(f"🔵 BULLISH ABSORPTION: YES")
        elif candle_data['absorption']['bearish_absorption']:
            print(f"🔴 BEARISH ABSORPTION: YES")
        else:
            print(f"⚪ ABSORPTION: NONE")
        
        print(f"{'='*100}\n")
    
    def reset_candle(self):
        """Reset candle"""
        self.current_candle = self.init_candle_data()
    
    async def process_message(self, message):
        """Process WebSocket message"""
        data = json.loads(message)
        
        if 'topic' in data and 'publicTrade' in data['topic']:
            if 'data' in data:
                for trade in data['data']:
                    self.process_trade(trade)
                    
                    # Update positions
                    current_price = float(trade['p'])
                    self.update_positions(current_price)
        
        elif 'topic' in data and 'kline' in data['topic']:
            if 'data' in data:
                for kline in data['data']:
                    if kline['confirm']:
                        close_time = int(kline['end'])
                        print(f"\n{'🔔'*50}")
                        print(f"⏰ CANDLE CLOSED: {datetime.fromtimestamp(close_time/1000)}")
                        print(f"{'🔔'*50}")
                        
                        # Store candle close time
                        self.current_candle['close_time'] = close_time
                        
                        candle_data = self.calculate_candle_data()
                        
                        if candle_data:
                            self.candle_history.append(candle_data)
                            
                            print(f"\n📚 Candle history length: {len(self.candle_history)}")
                            
                            if candle_data['absorption']['bullish_absorption']:
                                print(f"\n{'🔵'*20}")
                                print(f"🔵 BULLISH ABSORPTION DETECTED! 🔵")
                                print(f"{'🔵'*20}\n")
                            
                            if candle_data['absorption']['bearish_absorption']:
                                print(f"\n{'🔴'*20}")
                                print(f"🔴 BEARISH ABSORPTION DETECTED! 🔴")
                                print(f"{'🔴'*20}\n")
                            
                            signal = self.check_trade_setup()
                            if signal:
                                self.execute_trade(signal)
                            else:
                                print(f"\n⏳ Waiting for valid trade setup...")
                        
                        # Reset for next candle
                        self.reset_candle()
                        self.trades_processed = 0
                        print(f"\n{'─'*100}")
                        print(f"🔄 New candle started - collecting trades...")
                        print(f"{'─'*100}\n")
    
    async def connect(self):
        """Connect to Bybit WebSocket"""
        platform_name = "Bybit Testnet" if self.use_testnet else "Bybit Mainnet"
        
        print(f"\n{'='*100}")
        print(f"🚀 BYBIT ABSORPTION TRADER - STARTING")
        print(f"{'='*100}")
        print(f"Platform: {platform_name}")
        print(f"Symbol: {self.symbol}")
        print(f"Mode: {self.mode}")
        print(f"Timeframe: {self.timeframe} minutes")
        print(f"Position Size: ${self.position_size_usd}")
        print(f"Risk:Reward: 1:{self.risk_reward}")
        print(f"{'='*100}\n")
        
        print(f"🔌 Connecting to WebSocket...")
        print(f"   URL: {self.ws_url}")
        
        async with websockets.connect(self.ws_url) as ws:
            print(f"   ✅ WebSocket connected successfully!\n")
            
            # Subscribe to trades and klines
            subscribe_msg = {
                "op": "subscribe",
                "args": [
                    f"publicTrade.{self.symbol}",
                    f"kline.{self.timeframe}.{self.symbol}"
                ]
            }
            
            print(f"📡 Subscribing to data streams...")
            print(f"   ➊ Public trades: publicTrade.{self.symbol}")
            print(f"   ➋ Kline data: kline.{self.timeframe}.{self.symbol}")
            
            await ws.send(json.dumps(subscribe_msg))
            print(f"   ✅ Subscriptions sent\n")
            
            print(f"{'='*100}")
            print(f"🎬 LIVE TRADING STARTED - Waiting for market data...")
            print(f"{'='*100}\n")
            
            async for message in ws:
                try:
                    await self.process_message(message)
                except Exception as e:
                    print(f"❌ Error processing message: {e}")
                    import traceback
                    traceback.print_exc()
                    continue

async def main():
    """Main entry"""
    
    # ==============================================
    # BYBIT CONFIGURATION (NO PHONE REQUIRED!)
    # ==============================================
    
    # TESTNET (recommended - get keys from https://testnet.bybit.com)
    USE_TESTNET = True
    API_KEY = '06518dWrbfq3jPhp4c'
    API_SECRET = 'L5dv0HEJxfFq6eZkWbUkVpC1rp7X5AMdc8qw'
    
    symbol = 'BTCUSDT'
    timeframe = '15'  # minutes
    risk_reward = 3.0
    position_size_usd = 100
    mode = 'PAPER'
    
    # ==============================================
    
    print("\n" + "="*100)
    print("🚀 BYBIT - NO GEOGRAPHIC RESTRICTIONS!")
    print("="*100)
    print("1. Visit: https://testnet.bybit.com (or https://www.bybit.com for real)")
    print("2. Sign up with email only (no phone required)")
    print("3. Go to API Management and create keys")
    print("4. Paste keys above")
    print("5. Run the script!")
    print("="*100 + "\n")
    
    if 'your_' in API_KEY.lower():
        print("❌ Please update API_KEY and API_SECRET")
        print("   Testnet: https://testnet.bybit.com")
        print("   Mainnet: https://www.bybit.com\n")
        return
    
    try:
        trader = BybitAbsorptionTrader(
            api_key=API_KEY,
            api_secret=API_SECRET,
            symbol=symbol,
            timeframe=timeframe,
            risk_reward=risk_reward,
            position_size_usd=position_size_usd,
            mode=mode,
            use_testnet=USE_TESTNET
        )
        
        await trader.connect()
        
    except KeyboardInterrupt:
        print(f"\n🛑 Stopped")
        if 'trader' in locals():
            trader.display_performance()
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    print("📦 Install: pip install websockets pandas requests")
    asyncio.run(main())