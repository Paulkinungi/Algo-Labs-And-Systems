import asyncio
import websockets
import json
from datetime import datetime
from collections import defaultdict, deque
import pandas as pd
from binance.client import Client
from binance.enums import *

class AbsorptionAutoTrader:
    """
    Full Automated Absorption Trading System with:
    - Pattern detection
    - Automatic trade execution
    - Position tracking
    - Risk management
    - Performance monitoring
    """
    
    def __init__(self, api_key, api_secret, symbol='BTCUSDT', timeframe='15m', 
                 risk_reward=3.0, position_size_usd=100, mode='PAPER'):
        
        # Binance API setup
        self.client = Client(api_key, api_secret)
        self.symbol = symbol.upper()
        self.symbol_lower = symbol.lower()
        self.timeframe = timeframe
        self.risk_reward = risk_reward
        self.position_size_usd = position_size_usd
        self.mode = mode  # 'PAPER' or 'LIVE'
        
        # WebSocket URL
        self.base_url = "wss://stream.binance.com:9443/ws"
        
        # Trading state
        self.open_positions = {}  # Track all open positions
        self.closed_trades = []   # History of closed trades
        self.pending_orders = {}  # Orders waiting to be filled
        
        # Candle data
        self.candle_history = deque(maxlen=3)
        self.current_candle = self.init_candle_data()
        
        # Performance tracking
        self.total_trades = 0
        self.winning_trades = 0
        self.losing_trades = 0
        self.total_pnl = 0.0
        
        # Absorption thresholds
        self.VOLUME_MULTIPLIER = 3.0
        self.ZERO_STRIKE_THRESHOLD = 0.3
        self.MINIMAL_VOLUME_THRESHOLD = 0.05
        self.MIN_ZERO_STRIKES = 2
        
        self.tick_size = 1.0
        
        print(f"🤖 Absorption Auto-Trader Initialized")
        print(f"   Mode: {self.mode}")
        print(f"   Symbol: {self.symbol}")
        print(f"   Position Size: ${self.position_size_usd}")
        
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
        return f"{self.base_url}/{self.symbol_lower}@trade/{self.symbol_lower}@kline_{self.timeframe}"
    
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
        
        if is_buyer_maker:
            level['ask_volume'] += quantity
            level['ask_trades'] += 1
        else:
            level['bid_volume'] += quantity
            level['bid_trades'] += 1
    
    def calculate_candle_data(self):
        """Calculate candle orderflow data"""
        if not self.current_candle['trades']:
            return None
        
        trades = self.current_candle['trades']
        
        prices = [t['price'] for t in trades]
        open_price = prices[0]
        close_price = prices[-1]
        high_price = max(prices)
        low_price = min(prices)
        
        bid_volume = sum(t['quantity'] for t in trades if not t['is_sell'])
        ask_volume = sum(t['quantity'] for t in trades if t['is_sell'])
        
        delta = bid_volume - ask_volume
        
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
            'delta': delta,
            'strike_levels': strike_levels,
            'absorption': absorption
        }
    
    def detect_absorption(self, strike_levels, bid_volume, ask_volume):
        """Detect absorption patterns"""
        if not strike_levels:
            return {
                'bullish_absorption': False,
                'bearish_absorption': False,
                'details': {}
            }
        
        total_strikes = len(strike_levels)
        bid_zero = sum(1 for s in strike_levels if s['bid_volume'] == 0)
        ask_zero = sum(1 for s in strike_levels if s['ask_volume'] == 0)
        
        avg_bid = sum(s['bid_volume'] for s in strike_levels) / total_strikes
        avg_ask = sum(s['ask_volume'] for s in strike_levels) / total_strikes
        
        bid_minimal = sum(1 for s in strike_levels 
                         if s['bid_volume'] < avg_ask * self.MINIMAL_VOLUME_THRESHOLD)
        ask_minimal = sum(1 for s in strike_levels 
                         if s['ask_volume'] < avg_bid * self.MINIMAL_VOLUME_THRESHOLD)
        
        bid_weak_ratio = (bid_zero + bid_minimal) / total_strikes
        ask_weak_ratio = (ask_zero + ask_minimal) / total_strikes
        
        bullish_conditions = [
            ask_volume > bid_volume * self.VOLUME_MULTIPLIER,
            bid_weak_ratio >= self.ZERO_STRIKE_THRESHOLD,
            bid_zero >= self.MIN_ZERO_STRIKES
        ]
        bullish_absorption = all(bullish_conditions)
        
        bearish_conditions = [
            bid_volume > ask_volume * self.VOLUME_MULTIPLIER,
            ask_weak_ratio >= self.ZERO_STRIKE_THRESHOLD,
            ask_zero >= self.MIN_ZERO_STRIKES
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
                'bid_volume': round(bid_volume, 4),
                'ask_volume': round(ask_volume, 4)
            }
        }
    
    def check_trade_setup(self):
        """Check for valid absorption trade setup"""
        if len(self.candle_history) < 2:
            return None
        
        setup_candle = self.candle_history[-2]
        conf_candle = self.candle_history[-1]
        
        # BULLISH ABSORPTION SETUP
        if (setup_candle['absorption']['bullish_absorption'] and 
            conf_candle['is_bullish']):
            
            entry = conf_candle['close']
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
                'setup_candle': setup_candle,
                'confirmation_candle': conf_candle,
                'timestamp': datetime.now().isoformat()
            }
        
        # BEARISH ABSORPTION SETUP
        elif (setup_candle['absorption']['bearish_absorption'] and 
              conf_candle['is_bearish']):
            
            entry = conf_candle['close']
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
                'setup_candle': setup_candle,
                'confirmation_candle': conf_candle,
                'timestamp': datetime.now().isoformat()
            }
        
        return None
    
    def calculate_position_size(self, entry_price, stop_loss):
        """Calculate position size based on risk"""
        risk_per_trade = abs(entry_price - stop_loss)
        quantity = self.position_size_usd / entry_price
        
        # Get symbol info for min/max quantities
        try:
            symbol_info = self.client.get_symbol_info(self.symbol)
            filters = {f['filterType']: f for f in symbol_info['filters']}
            
            min_qty = float(filters['LOT_SIZE']['minQty'])
            max_qty = float(filters['LOT_SIZE']['maxQty'])
            step_size = float(filters['LOT_SIZE']['stepSize'])
            
            # Round to step size
            quantity = round(quantity / step_size) * step_size
            quantity = max(min_qty, min(quantity, max_qty))
            
        except Exception as e:
            print(f"⚠️  Error getting symbol info: {e}")
            quantity = round(quantity, 6)
        
        return quantity
    
    def execute_trade(self, signal):
        """Execute trade (PAPER or LIVE)"""
        
        print(f"\n{'='*100}")
        print(f"🎯 EXECUTING TRADE: {signal['type']}")
        print(f"{'='*100}")
        
        entry = signal['entry']
        stop_loss = signal['stop_loss']
        take_profit = signal['take_profit']
        
        # Calculate position size
        quantity = self.calculate_position_size(entry, stop_loss)
        
        print(f"Direction: {signal['direction']}")
        print(f"Entry: ${entry:.2f}")
        print(f"Stop Loss: ${stop_loss:.2f}")
        print(f"Take Profit: ${take_profit:.2f}")
        print(f"Quantity: {quantity} {self.symbol}")
        print(f"Position Value: ${quantity * entry:.2f}")
        
        if self.mode == 'PAPER':
            # PAPER TRADING - Simulate order
            order_id = f"PAPER_{datetime.now().timestamp()}"
            
            position = {
                'order_id': order_id,
                'signal': signal,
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
            print(f"\n✅ PAPER TRADE OPENED: {order_id}")
            
        elif self.mode == 'LIVE':
            # LIVE TRADING - Real orders
            try:
                # Place market order
                if signal['direction'] == 'BUY':
                    order = self.client.create_order(
                        symbol=self.symbol,
                        side=SIDE_BUY,
                        type=ORDER_TYPE_MARKET,
                        quantity=quantity
                    )
                else:  # SELL
                    order = self.client.create_order(
                        symbol=self.symbol,
                        side=SIDE_SELL,
                        type=ORDER_TYPE_MARKET,
                        quantity=quantity
                    )
                
                order_id = order['orderId']
                filled_price = float(order['fills'][0]['price']) if order['fills'] else entry
                
                # Place stop loss order
                sl_order = self.client.create_order(
                    symbol=self.symbol,
                    side=SIDE_SELL if signal['direction'] == 'BUY' else SIDE_BUY,
                    type=ORDER_TYPE_STOP_LOSS_LIMIT,
                    quantity=quantity,
                    stopPrice=stop_loss,
                    price=stop_loss,
                    timeInForce=TIME_IN_FORCE_GTC
                )
                
                # Place take profit order
                tp_order = self.client.create_order(
                    symbol=self.symbol,
                    side=SIDE_SELL if signal['direction'] == 'BUY' else SIDE_BUY,
                    type=ORDER_TYPE_LIMIT,
                    quantity=quantity,
                    price=take_profit,
                    timeInForce=TIME_IN_FORCE_GTC
                )
                
                position = {
                    'order_id': order_id,
                    'signal': signal,
                    'entry_price': filled_price,
                    'stop_loss': stop_loss,
                    'take_profit': take_profit,
                    'quantity': quantity,
                    'direction': signal['direction'],
                    'entry_time': datetime.now().isoformat(),
                    'status': 'OPEN',
                    'sl_order_id': sl_order['orderId'],
                    'tp_order_id': tp_order['orderId'],
                    'current_pnl': 0.0
                }
                
                self.open_positions[order_id] = position
                print(f"\n✅ LIVE TRADE OPENED: {order_id}")
                print(f"   Entry filled at: ${filled_price:.2f}")
                print(f"   SL Order: {sl_order['orderId']}")
                print(f"   TP Order: {tp_order['orderId']}")
                
            except Exception as e:
                print(f"\n❌ ERROR PLACING LIVE ORDER: {e}")
                return None
        
        print(f"{'='*100}\n")
        
        self.total_trades += 1
        self.save_position(position)
        
        return position
    
    def update_positions(self, current_price):
        """Update all open positions with current price"""
        
        for order_id, position in list(self.open_positions.items()):
            entry = position['entry_price']
            quantity = position['quantity']
            direction = position['direction']
            
            # Calculate current P&L
            if direction == 'BUY':
                pnl = (current_price - entry) * quantity
            else:  # SELL
                pnl = (entry - current_price) * quantity
            
            position['current_pnl'] = round(pnl, 2)
            
            # Check if SL or TP hit (for paper trading)
            if self.mode == 'PAPER':
                if direction == 'BUY':
                    if current_price <= position['stop_loss']:
                        self.close_position(order_id, position['stop_loss'], 'STOP_LOSS')
                    elif current_price >= position['take_profit']:
                        self.close_position(order_id, position['take_profit'], 'TAKE_PROFIT')
                else:  # SELL
                    if current_price >= position['stop_loss']:
                        self.close_position(order_id, position['stop_loss'], 'STOP_LOSS')
                    elif current_price <= position['take_profit']:
                        self.close_position(order_id, position['take_profit'], 'TAKE_PROFIT')
    
    def close_position(self, order_id, exit_price, reason):
        """Close a position"""
        
        if order_id not in self.open_positions:
            return
        
        position = self.open_positions[order_id]
        entry = position['entry_price']
        quantity = position['quantity']
        direction = position['direction']
        
        # Calculate final P&L
        if direction == 'BUY':
            pnl = (exit_price - entry) * quantity
        else:
            pnl = (entry - exit_price) * quantity
        
        position['exit_price'] = exit_price
        position['exit_time'] = datetime.now().isoformat()
        position['final_pnl'] = round(pnl, 2)
        position['exit_reason'] = reason
        position['status'] = 'CLOSED'
        
        # Update stats
        self.total_pnl += pnl
        if pnl > 0:
            self.winning_trades += 1
        else:
            self.losing_trades += 1
        
        # Move to closed trades
        self.closed_trades.append(position)
        del self.open_positions[order_id]
        
        print(f"\n{'='*80}")
        print(f"🔒 POSITION CLOSED: {order_id}")
        print(f"{'='*80}")
        print(f"Direction: {direction}")
        print(f"Entry: ${entry:.2f}")
        print(f"Exit: ${exit_price:.2f}")
        print(f"Reason: {reason}")
        print(f"P&L: ${pnl:.2f} ({'✅ PROFIT' if pnl > 0 else '❌ LOSS'})")
        print(f"{'='*80}\n")
        
        self.save_closed_trade(position)
        self.display_performance()
    
    def display_open_positions(self):
        """Display all open positions"""
        if not self.open_positions:
            return
        
        print(f"\n📊 OPEN POSITIONS ({len(self.open_positions)}):")
        for order_id, pos in self.open_positions.items():
            pnl_color = '🟢' if pos['current_pnl'] > 0 else '🔴' if pos['current_pnl'] < 0 else '⚪'
            print(f"  {pnl_color} {pos['direction']} | Entry: ${pos['entry_price']:.2f} | "
                  f"P&L: ${pos['current_pnl']:.2f}")
    
    def display_performance(self):
        """Display trading performance"""
        print(f"\n📈 PERFORMANCE SUMMARY:")
        print(f"  Total Trades: {self.total_trades}")
        print(f"  Winning: {self.winning_trades}")
        print(f"  Losing: {self.losing_trades}")
        
        if self.total_trades > 0:
            win_rate = (self.winning_trades / self.total_trades) * 100
            print(f"  Win Rate: {win_rate:.1f}%")
        
        pnl_color = '🟢' if self.total_pnl > 0 else '🔴'
        print(f"  Total P&L: {pnl_color} ${self.total_pnl:.2f}")
    
    def save_position(self, position):
        """Save position to file"""
        try:
            with open('open_positions.json', 'w') as f:
                json.dump(list(self.open_positions.values()), f, indent=2)
        except Exception as e:
            print(f"Error saving position: {e}")
    
    def save_closed_trade(self, trade):
        """Save closed trade to file"""
        try:
            df = pd.DataFrame([trade])
            try:
                existing = pd.read_csv('closed_trades.csv')
                df = pd.concat([existing, df], ignore_index=True)
            except FileNotFoundError:
                pass
            df.to_csv('closed_trades.csv', index=False)
        except Exception as e:
            print(f"Error saving trade: {e}")
    
    def reset_candle(self):
        """Reset current candle"""
        self.current_candle = self.init_candle_data()
    
    async def process_message(self, message):
        """Process WebSocket messages"""
        data = json.loads(message)
        
        if 'e' in data and data['e'] == 'trade':
            self.process_trade(data)
            
            # Update positions with current price
            current_price = float(data['p'])
            self.update_positions(current_price)
        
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
                    self.candle_history.append(candle_data)
                    
                    if candle_data['absorption']['bullish_absorption']:
                        print(f"🔵 BULLISH ABSORPTION DETECTED")
                    
                    if candle_data['absorption']['bearish_absorption']:
                        print(f"🔴 BEARISH ABSORPTION DETECTED")
                    
                    # Check for trade setup
                    signal = self.check_trade_setup()
                    
                    if signal:
                        # Execute trade
                        self.execute_trade(signal)
                    
                    # Display open positions
                    self.display_open_positions()
                
                self.reset_candle()
    
    async def connect(self):
        """Connect to Binance"""
        url = self.get_stream_url()
        
        print(f"\n🚀 ABSORPTION AUTO-TRADER")
        print(f"{'='*100}")
        print(f"Mode: {self.mode}")
        print(f"Symbol: {self.symbol}")
        print(f"Position Size: ${self.position_size_usd}")
        print(f"Risk:Reward: 1:{self.risk_reward}")
        print(f"{'='*100}\n")
        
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
    
    # CONFIGURATION
    API_KEY = 'your_api_key_here'  # Get from Binance
    API_SECRET = 'your_api_secret_here'
    
    symbol = 'BTCUSDT'
    timeframe = '15m'
    risk_reward = 3.0
    position_size_usd = 100  # $ per trade
    mode = 'PAPER'  # 'PAPER' or 'LIVE'
    
    trader = AbsorptionAutoTrader(
        api_key=API_KEY,
        api_secret=API_SECRET,
        symbol=symbol,
        timeframe=timeframe,
        risk_reward=risk_reward,
        position_size_usd=position_size_usd,
        mode=mode
    )
    
    try:
        await trader.connect()
    except KeyboardInterrupt:
        print(f"\n\n🛑 Trader stopped")
        trader.display_performance()
    except Exception as e:
        print(f"❌ Error: {e}")

if __name__ == "__main__":
    # Required: pip install python-binance websockets pandas
    asyncio.run(main())