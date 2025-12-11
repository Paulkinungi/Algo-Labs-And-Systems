import pandas as pd
import numpy as np
from scipy.signal import find_peaks
from datetime import datetime
from collections import defaultdict, deque
import warnings
import os
import gc
import json
warnings.filterwarnings('ignore')

# =============================
# 1. CONFIGURATION GRID
# =============================

CSV_FILE = "historical_data.csv"
CHUNK_SIZE = 500_000
TIMEFRAME_MINUTES = 15

# Configuration grid - test multiple combinations
CONFIGS = [
    # Format: {name, delta_period, lookback, rr, stop_loss%, min_delta, max_delta, min_div_strength}
    
    # BASELINE CONFIGS (varying delta thresholds)
    {'name': '1_delta_25', 'delta_period': 14, 'lookback': 100, 'rr': 3.0, 'stop_loss': 0.02, 
     'min_delta': -25, 'max_delta': 25, 'min_div_str': 0.1},
    
    {'name': '2_delta_50', 'delta_period': 14, 'lookback': 100, 'rr': 3.0, 'stop_loss': 0.02,
     'min_delta': -50, 'max_delta': 50, 'min_div_str': 0.1},
    
    {'name': '3_delta_75', 'delta_period': 14, 'lookback': 100, 'rr': 3.0, 'stop_loss': 0.02,
     'min_delta': -75, 'max_delta': 75, 'min_div_str': 0.1},
    
    {'name': '4_delta_100', 'delta_period': 14, 'lookback': 100, 'rr': 3.0, 'stop_loss': 0.02,
     'min_delta': -100, 'max_delta': 100, 'min_div_str': 0.1},
    
    # VARYING LOOKBACK PERIOD
    {'name': '5_lookback_50', 'delta_period': 14, 'lookback': 50, 'rr': 3.0, 'stop_loss': 0.02,
     'min_delta': -50, 'max_delta': 50, 'min_div_str': 0.1},
    
    {'name': '6_lookback_150', 'delta_period': 14, 'lookback': 150, 'rr': 3.0, 'stop_loss': 0.02,
     'min_delta': -50, 'max_delta': 50, 'min_div_str': 0.1},
    
    # VARYING RISK/REWARD
    {'name': '7_rr_2.0', 'delta_period': 14, 'lookback': 100, 'rr': 2.0, 'stop_loss': 0.02,
     'min_delta': -50, 'max_delta': 50, 'min_div_str': 0.1},
    
    {'name': '8_rr_4.0', 'delta_period': 14, 'lookback': 100, 'rr': 4.0, 'stop_loss': 0.02,
     'min_delta': -50, 'max_delta': 50, 'min_div_str': 0.1},
    
    # VARYING STOP LOSS
    {'name': '9_sl_1pct', 'delta_period': 14, 'lookback': 100, 'rr': 3.0, 'stop_loss': 0.01,
     'min_delta': -50, 'max_delta': 50, 'min_div_str': 0.1},
    
    {'name': '10_sl_3pct', 'delta_period': 14, 'lookback': 100, 'rr': 3.0, 'stop_loss': 0.03,
     'min_delta': -50, 'max_delta': 50, 'min_div_str': 0.1},
    
    # VARYING DIVERGENCE STRENGTH
    {'name': '11_divstr_0.05', 'delta_period': 14, 'lookback': 100, 'rr': 3.0, 'stop_loss': 0.02,
     'min_delta': -50, 'max_delta': 50, 'min_div_str': 0.05},
    
    {'name': '12_divstr_0.2', 'delta_period': 14, 'lookback': 100, 'rr': 3.0, 'stop_loss': 0.02,
     'min_delta': -50, 'max_delta': 50, 'min_div_str': 0.2},
    
    # VARYING DELTA SMOOTHING PERIOD
    {'name': '13_period_7', 'delta_period': 7, 'lookback': 100, 'rr': 3.0, 'stop_loss': 0.02,
     'min_delta': -50, 'max_delta': 50, 'min_div_str': 0.1},
    
    {'name': '14_period_21', 'delta_period': 21, 'lookback': 100, 'rr': 3.0, 'stop_loss': 0.02,
     'min_delta': -50, 'max_delta': 50, 'min_div_str': 0.1},
    
    # AGGRESSIVE CONFIGS
    {'name': '15_aggressive', 'delta_period': 7, 'lookback': 50, 'rr': 2.0, 'stop_loss': 0.015,
     'min_delta': -30, 'max_delta': 30, 'min_div_str': 0.05},
    
    # CONSERVATIVE CONFIGS
    {'name': '16_conservative', 'delta_period': 21, 'lookback': 150, 'rr': 4.0, 'stop_loss': 0.025,
     'min_delta': -75, 'max_delta': 75, 'min_div_str': 0.2},
    
    # OPTIMAL COMBO 1
    {'name': '17_optimal_1', 'delta_period': 14, 'lookback': 100, 'rr': 3.0, 'stop_loss': 0.02,
     'min_delta': -40, 'max_delta': 40, 'min_div_str': 0.15},
    
    # OPTIMAL COMBO 2
    {'name': '18_optimal_2', 'delta_period': 10, 'lookback': 75, 'rr': 2.5, 'stop_loss': 0.018,
     'min_delta': -60, 'max_delta': 60, 'min_div_str': 0.12},
    
    # TIGHT FILTERS
    {'name': '19_tight', 'delta_period': 14, 'lookback': 100, 'rr': 3.0, 'stop_loss': 0.02,
     'min_delta': -80, 'max_delta': 80, 'min_div_str': 0.25},
    
    # LOOSE FILTERS
    {'name': '20_loose', 'delta_period': 14, 'lookback': 100, 'rr': 3.0, 'stop_loss': 0.02,
     'min_delta': -20, 'max_delta': 20, 'min_div_str': 0.05},
]

POSITION_SIZE_USD = 100
TRANSACTION_FEE = 0.001
PRICE_PEAK_PROMINENCE_PCT = 0.01
DELTA_PEAK_PROMINENCE_PCT = 0.1
MIN_PEAK_DISTANCE = 5


# =============================
# 2. CANDLE BUILDER
# =============================
class CandleBuilder:
    def __init__(self, timeframe_minutes):
        self.timeframe_minutes = timeframe_minutes
        self.current_candle = {'trades': []}
        self.candle_start_time = None
        self.candle_history = deque(maxlen=500)
        
    def should_close_candle(self, ts):
        if self.candle_start_time is None:
            self.candle_start_time = ts
            return False
        
        if ts > 1e12:
            threshold = self.timeframe_minutes * 60 * 1_000_000
        elif ts > 1e10:
            threshold = self.timeframe_minutes * 60 * 1_000
        else:
            threshold = self.timeframe_minutes * 60
        
        return (ts - self.candle_start_time) >= threshold
    
    def process_trade(self, price, qty, ts, is_seller):
        self.current_candle['trades'].append({
            'price': price, 'qty': qty, 'ts': ts, 'is_seller': is_seller
        })
    
    def close_candle(self, close_ts):
        trades = self.current_candle['trades']
        if not trades:
            return None
        
        prices = [t['price'] for t in trades]
        buy_volume = sum(t['qty'] for t in trades if not t['is_seller'])
        sell_volume = sum(t['qty'] for t in trades if t['is_seller'])
        
        candle = {
            'timestamp': close_ts,
            'open': prices[0],
            'high': max(prices),
            'low': min(prices),
            'close': prices[-1],
            'volume': buy_volume + sell_volume,
            'delta': buy_volume - sell_volume
        }
        
        self.candle_history.append(candle)
        self.current_candle = {'trades': []}
        self.candle_start_time = close_ts
        
        return candle
    
    def get_candles_df(self):
        if not self.candle_history:
            return None
        return pd.DataFrame(list(self.candle_history))


# =============================
# 3. INDICATORS & DIVERGENCE
# =============================
def calculate_delta_smooth(delta_series, period):
    return delta_series.rolling(window=period, min_periods=1).mean()


def detect_peaks_realtime(series, distance=5, prominence=None):
    arr = series.values if isinstance(series, pd.Series) else np.array(series)
    arr = arr.flatten()
    
    if prominence is None:
        data_range = arr.max() - arr.min()
        prominence = data_range * 0.01
    
    peaks, _ = find_peaks(arr, distance=distance, prominence=prominence)
    troughs, _ = find_peaks(-arr, distance=distance, prominence=prominence)
    return peaks, troughs


def find_delta_divergences(prices, delta, lookback, min_div_strength):
    if len(prices) < lookback:
        return {'bullish': False, 'bearish': False, 'strength': 0}
    
    recent_prices = prices.iloc[-lookback:]
    recent_delta = delta.iloc[-lookback:]
    
    price_range = recent_prices.max() - recent_prices.min()
    price_prominence = price_range * PRICE_PEAK_PROMINENCE_PCT
    
    delta_range = recent_delta.max() - recent_delta.min()
    delta_prominence = delta_range * DELTA_PEAK_PROMINENCE_PCT if delta_range > 0 else 1.0
    
    price_peaks, price_troughs = detect_peaks_realtime(
        recent_prices, MIN_PEAK_DISTANCE, price_prominence
    )
    delta_peaks, delta_troughs = detect_peaks_realtime(
        recent_delta, MIN_PEAK_DISTANCE, delta_prominence
    )
    
    signals = {'bullish': False, 'bearish': False, 'strength': 0}
    
    # Bullish divergence
    if len(price_troughs) >= 2 and len(delta_troughs) >= 2:
        pt_last, pt_prev = price_troughs[-1], price_troughs[-2]
        dt_last, dt_prev = delta_troughs[-1], delta_troughs[-2]
        
        price_diff = recent_prices.iloc[pt_last] - recent_prices.iloc[pt_prev]
        delta_diff = recent_delta.iloc[dt_last] - recent_delta.iloc[dt_prev]
        
        if price_diff < 0 and delta_diff > 0:
            strength = abs(delta_diff / (abs(recent_delta.iloc[dt_prev]) + 1))
            if strength >= min_div_strength:
                signals['bullish'] = True
                signals['strength'] = strength
    
    # Bearish divergence
    if len(price_peaks) >= 2 and len(delta_peaks) >= 2:
        pp_last, pp_prev = price_peaks[-1], price_peaks[-2]
        dp_last, dp_prev = delta_peaks[-1], delta_peaks[-2]
        
        price_diff = recent_prices.iloc[pp_last] - recent_prices.iloc[pp_prev]
        delta_diff = recent_delta.iloc[dp_last] - recent_delta.iloc[dp_prev]
        
        if price_diff > 0 and delta_diff < 0:
            strength = abs(delta_diff / (abs(recent_delta.iloc[dp_prev]) + 1))
            if strength >= min_div_strength:
                signals['bearish'] = True
                signals['strength'] = strength
    
    return signals


# =============================
# 4. BACKTEST ENGINE
# =============================
class DeltaDivergenceBacktester:
    def __init__(self, config):
        self.config = config
        self.open_positions = []
        self.trades = []
        self.total_pnl = 0.0
        self.peak_equity = POSITION_SIZE_USD
        self.max_drawdown = 0.0
        
    def check_signal(self, df):
        cfg = self.config
        if len(df) < cfg['lookback'] + cfg['delta_period']:
            return None
        
        signals = find_delta_divergences(
            df['close'], df['delta_smooth'], 
            cfg['lookback'], cfg['min_div_str']
        )
        
        current_delta = df['delta_smooth'].iloc[-1]
        current_price = df['close'].iloc[-1]
        
        # LONG: Bullish divergence + extreme negative delta
        if signals['bullish'] and current_delta < cfg['min_delta']:
            entry = current_price
            stop_distance = entry * cfg['stop_loss']
            return {
                'dir': 'LONG',
                'entry': entry,
                'sl': entry - stop_distance,
                'tp': entry + (stop_distance * cfg['rr']),
                'strength': signals['strength']
            }
        
        # SHORT: Bearish divergence + extreme positive delta
        elif signals['bearish'] and current_delta > cfg['max_delta']:
            entry = current_price
            stop_distance = entry * cfg['stop_loss']
            return {
                'dir': 'SHORT',
                'entry': entry,
                'sl': entry + stop_distance,
                'tp': entry - (stop_distance * cfg['rr']),
                'strength': signals['strength']
            }
        
        return None
    
    def open_position(self, signal):
        qty = POSITION_SIZE_USD / signal['entry']
        self.open_positions.append({
            'entry': signal['entry'], 'sl': signal['sl'], 'tp': signal['tp'],
            'qty': qty, 'dir': signal['dir'], 'strength': signal['strength']
        })
    
    def update_positions(self, price):
        closed = []
        for pos in self.open_positions[:]:
            if pos['dir'] == 'LONG':
                if price <= pos['sl']:
                    self.close_position(pos, pos['sl'], 'SL')
                    closed.append(pos)
                elif price >= pos['tp']:
                    self.close_position(pos, pos['tp'], 'TP')
                    closed.append(pos)
            else:
                if price >= pos['sl']:
                    self.close_position(pos, pos['sl'], 'SL')
                    closed.append(pos)
                elif price <= pos['tp']:
                    self.close_position(pos, pos['tp'], 'TP')
                    closed.append(pos)
        
        for p in closed:
            self.open_positions.remove(p)
        
        equity = POSITION_SIZE_USD + self.total_pnl
        self.peak_equity = max(self.peak_equity, equity)
        self.max_drawdown = max(self.max_drawdown, self.peak_equity - equity)
    
    def close_position(self, pos, exit_price, reason):
        if pos['dir'] == 'LONG':
            pnl = (exit_price - pos['entry']) * pos['qty']
        else:
            pnl = (pos['entry'] - exit_price) * pos['qty']
        
        pnl -= (pos['entry'] * pos['qty'] * TRANSACTION_FEE)
        pnl -= (exit_price * pos['qty'] * TRANSACTION_FEE)
        
        self.total_pnl += pnl
        self.trades.append({'pnl': pnl, 'reason': reason})
    
    def get_results(self):
        if not self.trades:
            return {
                'config': self.config['name'], 'trades': 0, 'win_rate': 0.0,
                'total_pnl': 0.0, 'pf': 0.0, 'dd%': 0.0, 'ret%': 0.0
            }
        
        wins = sum(1 for t in self.trades if t['pnl'] > 0)
        profit = sum(t['pnl'] for t in self.trades if t['pnl'] > 0)
        loss = abs(sum(t['pnl'] for t in self.trades if t['pnl'] <= 0))
        pf = profit / loss if loss > 0 else 999.0
        
        return {
            'config': self.config['name'],
            'trades': len(self.trades),
            'win_rate': round(wins / len(self.trades) * 100, 1),
            'total_pnl': round(self.total_pnl, 2),
            'pf': round(pf, 2) if pf < 999 else 999,
            'dd%': round(self.max_drawdown / POSITION_SIZE_USD * 100, 2),
            'ret%': round(self.total_pnl / POSITION_SIZE_USD * 100, 2)
        }


# =============================
# 5. MAIN EXECUTION
# =============================
def run_optimization():
    print("\n" + "="*80)
    print("DELTA DIVERGENCE OPTIMIZER - TESTING 20 CONFIGURATIONS".center(80))
    print("="*80)
    print(f"Started at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
    
    if not os.path.exists(CSV_FILE):
        print(f"✗ Error: {CSV_FILE} not found!")
        return
    
    results = []
    
    for cfg in CONFIGS:
        print(f"Running {cfg['name']:20} ... ", end='', flush=True)
        
        candle_builder = CandleBuilder(TIMEFRAME_MINUTES)
        backtester = DeltaDivergenceBacktester(cfg)
        
        # Process CSV in chunks
        for chunk in pd.read_csv(
            CSV_FILE,
            header=None,
            names=['price', 'quantity', 'timestamp', 'is_buyer_maker'],
            usecols=[1, 2, 4, 5],
            dtype={'price': float, 'quantity': float, 'timestamp': int, 'is_buyer_maker': bool},
            chunksize=CHUNK_SIZE
        ):
            for _, row in chunk.iterrows():
                ts = row['timestamp']
                price = row['price']
                
                if candle_builder.should_close_candle(ts):
                    candle = candle_builder.close_candle(ts)
                    
                    if len(candle_builder.candle_history) >= cfg['lookback'] + cfg['delta_period']:
                        df = candle_builder.get_candles_df()
                        df['delta_smooth'] = calculate_delta_smooth(df['delta'], cfg['delta_period'])
                        
                        signal = backtester.check_signal(df)
                        if signal:
                            backtester.open_position(signal)
                
                candle_builder.process_trade(price, row['quantity'], ts, row['is_buyer_maker'])
                backtester.update_positions(price)
        
        res = backtester.get_results()
        results.append(res)
        print(f"Done → {res['trades']} trades | ${res['total_pnl']:+.2f}")
        
        del candle_builder, backtester
        gc.collect()
    
    # Print ranking
    print("\n" + "="*80)
    print("FINAL RANKING BY P&L".center(80))
    print("="*80)
    print(f"{'Rank':<5} {'Config':<20} {'Trades':<8} {'Win%':<8} {'P&L':<12} {'PF':<6} {'DD%':<8} {'Ret%':<8}")
    print("-"*80)
    
    for i, r in enumerate(sorted(results, key=lambda x: x['total_pnl'], reverse=True), 1):
        print(f"{i:<5} {r['config']:<20} {r['trades']:<8} {r['win_rate']:<7.1f}% "
              f"${r['total_pnl']:<10.2f} {r['pf']:<6} {r['dd%']:<7.2f}% {r['ret%']:<7.1f}%")
    
    # Save results
    ts = datetime.now().strftime('%Y%m%d_%H%M%S')
    with open(f'delta_results_{ts}.json', 'w') as f:
        json.dump({'timestamp': ts, 'results': results}, f, indent=2)
    pd.DataFrame(results).to_csv(f'delta_summary_{ts}.csv', index=False)
    
    print("\n" + "="*80)
    print(f"✓ Optimization Complete! Files saved with timestamp {ts}")
    print("="*80 + "\n")


if __name__ == "__main__":
    run_optimization()