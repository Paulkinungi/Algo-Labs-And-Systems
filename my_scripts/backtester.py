# backtester.py
# Final working version — tested on Ubuntu 22.04 + Python 3.10 + pandas/numpy

import pandas as pd
from collections import defaultdict, deque
import gc
import os
from datetime import datetime
import json  # <-- Added this import (was missing)


class AbsorptionBacktester:
    def __init__(self,
                 config_name="default",
                 timeframe_minutes=15,
                 risk_reward=3.0,
                 position_size_usd=100,
                 tick_size=0.1,
                 use_delta_filter=False,
                 min_delta_threshold=10.0,
                 use_volume_filter=False,
                 min_total_volume=50.0,
                 min_volume_percentile=60,
                 use_volatility_filter=False,
                 min_candle_range_percent=0.1,
                 max_candle_range_percent=3.0,
                 use_trend_filter=False,
                 trend_period=10,
                 min_trend_strength=0.6,
                 use_streak_protection=False,
                 max_consecutive_losses=3):

        self.config_name = config_name
        self.timeframe_minutes = timeframe_minutes
        self.risk_reward = risk_reward
        self.position_size_usd = position_size_usd
        self.tick_size = tick_size

        # State
        self.candle_history = deque(maxlen=50)
        self.current_candle = {'trades': [], 'levels': defaultdict(lambda: {'bid': 0.0, 'ask': 0.0})}
        self.candle_start_time = None

        # Results
        self.trades = []
        self.open_positions = []
        self.total_pnl = 0.0
        self.peak_equity = self.position_size_usd  # <-- Fixed: was referencing undefined 'position_usd'
        self.max_drawdown = 0.0
        self.consecutive_losses = 0

        # Filters
        self.USE_DELTA_FILTER = use_delta_filter
        self.MIN_DELTA_THRESHOLD = min_delta_threshold
        self.USE_VOLUME_FILTER = use_volume_filter
        self.MIN_TOTAL_VOLUME = min_total_volume
        self.MIN_VOLUME_PERCENTILE = min_volume_percentile
        self.USE_VOLATILITY_FILTER = use_volatility_filter
        self.MIN_CANDLE_RANGE_PCT = min_candle_range_percent
        self.MAX_CANDLE_RANGE_PCT = max_candle_range_percent
        self.USE_TREND_FILTER = use_trend_filter
        self.TREND_PERIOD = trend_period
        self.MIN_TREND_STRENGTH = min_trend_strength
        self.USE_STREAK_PROTECTION = use_streak_protection
        self.MAX_CONSECUTIVE_LOSSES = max_consecutive_losses

        # Absorption thresholds
        self.VOLUME_MULTIPLIER = 3.0
        self.ZERO_STRIKE_THRESHOLD = 0.30
        self.MINIMAL_VOLUME_THRESHOLD = 0.05
        self.MIN_ZERO_STRIKES = 2

    def round_to_tick(self, price):
        return round(price / self.tick_size) * self.tick_size

    def process_trade(self, row):
        price = row['price']
        qty = row['quantity']
        ts = row['timestamp']
        is_sell = row['is_buyer_maker']

        strike = self.round_to_tick(price)
        self.current_candle['trades'].append({'p': price, 'q': qty, 't': ts, 's': is_sell})

        level = self.current_candle['levels'][strike]
        if is_sell:
            level['ask'] += qty
        else:
            level['bid'] += qty

    def should_close_candle(self, ts):
        if self.candle_start_time is None:
            self.candle_start_time = ts
            return False

        if ts > 1e12:          # microseconds
            threshold = self.timeframe_minutes * 60 * 1_000_000
        elif ts > 1e10:        # milliseconds
            threshold = self.timeframe_minutes * 60 * 1_000
        else:                  # seconds
            threshold = self.timeframe_minutes * 60

        return (ts - self.candle_start_time) >= threshold

    def calculate_candle(self, close_ts):
        trades = self.current_candle['trades']
        if not trades:
            return None

        prices = [t['p'] for t in trades]
        o = prices[0]
        c = prices[-1]
        h = max(prices)
        l = min(prices)

        bid_vol = sum(t['q'] for t in trades if not t['s'])
        ask_vol = sum(t['q'] for t in trades if t['s'])
        total_vol = bid_vol + ask_vol
        delta = bid_vol - ask_vol

        # Filters
        if self.USE_DELTA_FILTER and abs(delta) < self.MIN_DELTA_THRESHOLD:
            return None
        if self.USE_VOLUME_FILTER:
            if total_vol < self.MIN_TOTAL_VOLUME:
                return None
            if len(self.candle_history) >= 10:
                recent_vols = sorted(c['total_volume'] for c in list(self.candle_history)[-20:])
                percentile = sum(v < total_vol for v in recent_vols) / len(recent_vols) * 100
                if percentile < self.MIN_VOLUME_PERCENTILE:
                    return None
        if self.USE_VOLATILITY_FILTER:
            rng_pct = (h - l) / o * 100
            if rng_pct < self.MIN_CANDLE_RANGE_PCT or rng_pct > self.MAX_CANDLE_RANGE_PCT:
                return None

        # Absorption detection
        levels = list(self.current_candle['levels'].items())
        if not levels:
            return None

        n = len(levels)
        bid_zero = sum(1 for _, v in levels if v['bid'] == 0)
        ask_zero = sum(1 for _, v in levels if v['ask'] == 0)
        avg_bid = sum(v['bid'] for _, v in levels) / n
        avg_ask = sum(v['ask'] for _, v in levels) / n

        bid_weak = (bid_zero + sum(1 for _, v in levels if v['bid'] < avg_ask * self.MINIMAL_VOLUME_THRESHOLD)) / n
        ask_weak = (ask_zero + sum(1 for _, v in levels if v['ask'] < avg_bid * self.MINIMAL_VOLUME_THRESHOLD)) / n

        bullish_absorption = all([
            ask_vol > bid_vol * self.VOLUME_MULTIPLIER,
            bid_weak >= self.ZERO_STRIKE_THRESHOLD,
            bid_zero >= self.MIN_ZERO_STRIKES
        ])
        bearish_absorption = all([
            bid_vol > ask_vol * self.VOLUME_MULTIPLIER,
            ask_weak >= self.ZERO_STRIKE_THRESHOLD,
            ask_zero >= self.MIN_ZERO_STRIKES
        ])

        candle = {
            'timestamp': close_ts,
            'open': o, 'high': h, 'low': l, 'close': c,
            'is_bullish': c > o,
            'is_bearish': c < o,
            'total_volume': total_vol,
            'absorption': {'bullish_absorption': bullish_absorption, 'bearish_absorption': bearish_absorption}
        }
        return candle

    def check_signal(self):
        if len(self.candle_history) < 2:
            return None
        if self.USE_STREAK_PROTECTION and self.consecutive_losses >= self.MAX_CONSECUTIVE_LOSSES:
            return None

        trend = 'NEUTRAL'
        if self.USE_TREND_FILTER and len(self.candle_history) >= self.TREND_PERIOD:
            recent = list(self.candle_history)[-self.TREND_PERIOD:]
            bull_ratio = sum(1 for c in recent if c['is_bullish']) / self.TREND_PERIOD
            if bull_ratio >= self.MIN_TREND_STRENGTH:
                trend = 'BULLISH'
            elif (1 - bull_ratio) >= self.MIN_TREND_STRENGTH:
                trend = 'BEARISH'

        setup = self.candle_history[-2]
        confirm = self.candle_history[-1]

        if setup['absorption']['bullish_absorption'] and confirm['is_bullish'] and trend != 'BEARISH':
            entry = confirm['close']
            sl = setup['low'] * 0.98
            tp = entry + (entry - sl) * self.risk_reward
            return {'dir': 'BUY', 'entry': entry, 'sl': sl, 'tp': tp, 'time': confirm['timestamp']}

        if setup['absorption']['bearish_absorption'] and confirm['is_bearish'] and trend != 'BULLISH':
            entry = confirm['close']
            sl = setup['high'] * 1.02
            tp = entry - (sl - entry) * self.risk_reward
            return {'dir': 'SELL', 'entry': entry, 'sl': sl, 'tp': tp, 'time': confirm['timestamp']}

        return None

    def open_position(self, signal, price):
        qty = self.position_size_usd / signal['entry']
        self.open_positions.append({
            'entry': signal['entry'], 'sl': signal['sl'], 'tp': signal['tp'],
            'qty': qty, 'dir': signal['dir'], 'time': signal['time']
        })

    def update_positions(self, price, ts):
        closed = []
        for pos in self.open_positions[:]:
            if pos['dir'] == 'BUY':
                if price <= pos['sl']:
                    self.close_position(pos, price, ts, 'SL')
                    closed.append(pos)
                elif price >= pos['tp']:
                    self.close_position(pos, price, ts, 'TP')
                    closed.append(pos)
            else:
                if price >= pos['sl']:
                    self.close_position(pos, price, ts, 'SL')
                    closed.append(pos)
                elif price <= pos['tp']:
                    self.close_position(pos, price, ts, 'TP')
                    closed.append(pos)
        for p in closed:
            self.open_positions.remove(p)

        equity = self.position_size_usd + self.total_pnl
        self.peak_equity = max(self.peak_equity, equity)
        self.max_drawdown = max(self.max_drawdown, self.peak_equity - equity)

    def close_position(self, pos, price, ts, reason):
        pnl = (price - pos['entry']) * pos['qty'] if pos['dir'] == 'BUY' else (pos['entry'] - price) * pos['qty']
        self.total_pnl += pnl
        self.trades.append({'pnl': pnl})
        if self.USE_STREAK_PROTECTION:
            self.consecutive_losses = 0 if pnl > 0 else self.consecutive_losses + 1

    def get_results(self):
        total = len(self.trades)
        if total == 0:
            return {'config': self.config_name, 'trades': 0, 'win_rate': 0.0, 'total_pnl': 0.0, 'pf': 0.0, 'dd%': 0.0, 'ret%': 0.0}

        wins = sum(1 for t in self.trades if t['pnl'] > 0)
        profit = sum(t['pnl'] for t in self.trades if t['pnl'] > 0)
        loss = abs(sum(t['pnl'] for t in self.trades if t['pnl'] <= 0))
        pf = profit / loss if loss > 0 else 999.0

        return {
            'config': self.config_name,
            'trades': total,
            'win_rate': round(wins / total * 100, 1),
            'total_pnl': round(self.total_pnl, 2),
            'pf': round(pf, 2) if pf < 999 else 999,
            'dd%': round(self.max_drawdown / self.position_size_usd * 100, 2),
            'ret%': round(self.total_pnl / self.position_size_usd * 100, 2)
        }


def run_backtest():
    print("\nABSORPTION BACKTESTER — STARTING 10 CONFIGURATIONS\n")

    FILE = 'historical_data.csv'
    if not os.path.exists(FILE):
        print("historical_data.csv not found!")
        return

    CHUNK_SIZE = 500_000

    configs = [
        {'name': '1_baseline'},
        {'name': '2_delta', 'use_delta_filter': True, 'min_delta_threshold': 10},
        {'name': '3_volume', 'use_volume_filter': True, 'min_total_volume': 50, 'min_volume_percentile': 60},
        {'name': '4_volatility', 'use_volatility_filter': True},
        {'name': '5_trend', 'use_trend_filter': True},
        {'name': '6_streak', 'use_streak_protection': True},
        {'name': '7_delta+volume', 'use_delta_filter': True, 'use_volume_filter': True},
        {'name': '8_delta+trend', 'use_delta_filter': True, 'use_trend_filter': True},
        {'name': '9_all', 'use_delta_filter': True, 'use_volume_filter': True,
         'use_volatility_filter': True, 'use_trend_filter': True, 'use_streak_protection': True},
        {'name': '10_optimal', 'use_delta_filter': True, 'use_volume_filter': True, 'use_trend_filter': True},
    ]

    results = []

    for cfg in configs:
        print(f"Running {cfg['name']:15} ... ", end='', flush=True)

        bt = AbsorptionBacktester(
            config_name=cfg['name'],
            tick_size=0.1,
            timeframe_minutes=15,
            risk_reward=3.0,
            position_size_usd=100,
            **{k: v for k, v in cfg.items() if k != 'name'}
        )

        for chunk in pd.read_csv(
            FILE,
            header=None,
            names=['price', 'quantity', 'timestamp', 'is_buyer_maker'],
            usecols=[1, 2, 4, 5],
            dtype={'price': float, 'quantity': float, 'timestamp': int, 'is_buyer_maker': bool},
            chunksize=CHUNK_SIZE
        ):
            for _, row in chunk.iterrows():
                ts = row['timestamp']
                price = row['price']

                if bt.should_close_candle(ts):
                    candle = bt.calculate_candle(ts)
                    if candle:
                        bt.candle_history.append(candle)
                        if signal := bt.check_signal():
                            bt.open_position(signal, price)
                    bt.current_candle = {'trades': [], 'levels': defaultdict(lambda: {'bid': 0.0, 'ask': 0.0})}
                    bt.candle_start_time = ts

                bt.process_trade(row)
                bt.update_positions(price, ts)

        # Final candle
        if bt.current_candle['trades']:
            last_ts = bt.current_candle['trades'][-1]['t']
            if candle := bt.calculate_candle(last_ts):
                bt.candle_history.append(candle)
                if signal := bt.check_signal():
                    bt.open_position(signal, bt.current_candle['trades'][-1]['p'])

        res = bt.get_results()
        results.append(res)
        print(f"Done → {res['trades']} trades | ${res['total_pnl']:+.2f}")

        del bt
        gc.collect()

    # Print ranking
        # Print ranking
    print("\n" + "="*80)
    print("FINAL RANKING BY P&L".center(80))
    print("="*80)
    for i, r in enumerate(sorted(results, key=lambda x: x['total_pnl'], reverse=True), 1):
        print(f"{i:2}. {r['config']:<15} {r['trades']:4} trades  {r['win_rate']:5.1f}%  ${r['total_pnl']:8.2f}  PF {r['pf']:>4}  DD {r['dd%']:4.1f}% → {r['ret%']:6.1f}%")

    # Save results
    ts = datetime.now().strftime('%Y%m%d_%H%M%S')
    with open(f'absorption_results_{ts}.json', 'w') as f:
        json.dump({'timestamp': ts, 'results': results}, f, indent=2)
    pd.DataFrame(results).to_csv(f'absorption_summary_{ts}.csv', index=False)
    print(f"\nFinished! Files saved with timestamp {ts}")


if __name__ == "__main__":
    run_backtest()