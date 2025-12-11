#Script to trade the refined absorption strategy with the best optimisation settings(8_delta+trend) from the backtester.py file

import pandas as pd
from collections import defaultdict, deque
import gc
import os
from datetime import datetime
import json
import numpy as np

class EnhancedAbsorptionBacktester:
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

        # Results - ENHANCED tracking
        self.trades = []
        self.open_positions = []
        self.total_pnl = 0.0
        self.peak_equity = self.position_size_usd
        self.max_drawdown = 0.0
        self.consecutive_losses = 0
        self.equity_curve = []
        self.daily_returns = defaultdict(float)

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

        if ts > 1e12:
            threshold = self.timeframe_minutes * 60 * 1_000_000
        elif ts > 1e10:
            threshold = self.timeframe_minutes * 60 * 1_000
        else:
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
            'delta': delta,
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
            return {'dir': 'BUY', 'entry': entry, 'sl': sl, 'tp': tp, 'time': confirm['timestamp'], 'trend': trend}

        if setup['absorption']['bearish_absorption'] and confirm['is_bearish'] and trend != 'BULLISH':
            entry = confirm['close']
            sl = setup['high'] * 1.02
            tp = entry - (sl - entry) * self.risk_reward
            return {'dir': 'SELL', 'entry': entry, 'sl': sl, 'tp': tp, 'time': confirm['timestamp'], 'trend': trend}

        return None

    def open_position(self, signal, price):
        qty = self.position_size_usd / signal['entry']
        self.open_positions.append({
            'entry': signal['entry'], 'sl': signal['sl'], 'tp': signal['tp'],
            'qty': qty, 'dir': signal['dir'], 'time': signal['time'], 'trend': signal.get('trend', 'NEUTRAL')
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
        
        # Track equity curve
        self.equity_curve.append({'timestamp': ts, 'equity': equity})

    def close_position(self, pos, price, ts, reason):
        pnl = (price - pos['entry']) * pos['qty'] if pos['dir'] == 'BUY' else (pos['entry'] - price) * pos['qty']
        
        # Calculate additional metrics
        risk = abs(pos['entry'] - pos['sl']) * pos['qty']
        r_multiple = pnl / risk if risk > 0 else 0
        hold_time_ms = ts - pos['time']
        
        self.total_pnl += pnl
        
        # Store detailed trade information
        self.trades.append({
            'pnl': pnl,
            'direction': pos['dir'],
            'entry_price': pos['entry'],
            'exit_price': price,
            'exit_reason': reason,
            'quantity': pos['qty'],
            'entry_time': pos['time'],
            'exit_time': ts,
            'hold_time_ms': hold_time_ms,
            'risk': risk,
            'r_multiple': r_multiple,
            'sl': pos['sl'],
            'tp': pos['tp'],
            'trend': pos.get('trend', 'NEUTRAL')
        })
        
        # Track daily P&L
        date = datetime.fromtimestamp(ts / 1000).date()
        self.daily_returns[date] += pnl
        
        if self.USE_STREAK_PROTECTION:
            self.consecutive_losses = 0 if pnl > 0 else self.consecutive_losses + 1

    def calculate_advanced_metrics(self):
        """Calculate detailed performance metrics for real-world strategy assessment"""
        if not self.trades:
            return {}
        
        df = pd.DataFrame(self.trades)
        
        # Basic metrics
        total_trades = len(df)
        winning_trades = df[df['pnl'] > 0]
        losing_trades = df[df['pnl'] <= 0]
        
        win_rate = len(winning_trades) / total_trades * 100
        
        # P&L metrics
        gross_profit = winning_trades['pnl'].sum() if len(winning_trades) > 0 else 0
        gross_loss = abs(losing_trades['pnl'].sum()) if len(losing_trades) > 0 else 0
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else 999
        
        avg_win = winning_trades['pnl'].mean() if len(winning_trades) > 0 else 0
        avg_loss = losing_trades['pnl'].mean() if len(losing_trades) > 0 else 0
        
        # R-multiple analysis
        avg_r = df['r_multiple'].mean()
        expectancy = df['pnl'].mean()
        
        # Consecutive metrics
        df['win'] = df['pnl'] > 0
        df['streak'] = (df['win'] != df['win'].shift()).cumsum()
        win_streaks = df[df['win']].groupby('streak').size()
        loss_streaks = df[~df['win']].groupby('streak').size()
        
        max_win_streak = win_streaks.max() if len(win_streaks) > 0 else 0
        max_loss_streak = loss_streaks.max() if len(loss_streaks) > 0 else 0
        
        # Drawdown analysis
        equity_df = pd.DataFrame(self.equity_curve)
        if len(equity_df) > 0:
            equity_df['peak'] = equity_df['equity'].cummax()
            equity_df['drawdown'] = equity_df['peak'] - equity_df['equity']
            equity_df['drawdown_pct'] = equity_df['drawdown'] / equity_df['peak'] * 100
            max_dd_pct = equity_df['drawdown_pct'].max()
        else:
            max_dd_pct = 0
        
        # Time analysis
        df['hold_time_hours'] = df['hold_time_ms'] / (1000 * 3600)
        avg_hold_time = df['hold_time_hours'].mean()
        
        # Direction analysis
        long_trades = df[df['direction'] == 'BUY']
        short_trades = df[df['direction'] == 'SELL']
        
        long_wr = len(long_trades[long_trades['pnl'] > 0]) / len(long_trades) * 100 if len(long_trades) > 0 else 0
        short_wr = len(short_trades[short_trades['pnl'] > 0]) / len(short_trades) * 100 if len(short_trades) > 0 else 0
        
        # Exit reason analysis
        tp_exits = len(df[df['exit_reason'] == 'TP'])
        sl_exits = len(df[df['exit_reason'] == 'SL'])
        
        # Sharpe ratio (simplified)
        daily_ret = pd.Series(list(self.daily_returns.values()))
        sharpe = (daily_ret.mean() / daily_ret.std() * np.sqrt(365)) if daily_ret.std() > 0 else 0
        
        return {
            'total_trades': total_trades,
            'win_rate': round(win_rate, 2),
            'total_pnl': round(self.total_pnl, 2),
            'profit_factor': round(profit_factor, 2) if profit_factor < 999 else 999,
            'gross_profit': round(gross_profit, 2),
            'gross_loss': round(gross_loss, 2),
            'avg_win': round(avg_win, 2),
            'avg_loss': round(avg_loss, 2),
            'avg_r_multiple': round(avg_r, 2),
            'expectancy': round(expectancy, 2),
            'max_win_streak': int(max_win_streak),
            'max_loss_streak': int(max_loss_streak),
            'max_drawdown_pct': round(max_dd_pct, 2),
            'avg_hold_time_hours': round(avg_hold_time, 2),
            'long_trades': len(long_trades),
            'long_win_rate': round(long_wr, 2),
            'short_trades': len(short_trades),
            'short_win_rate': round(short_wr, 2),
            'tp_exits': tp_exits,
            'sl_exits': sl_exits,
            'tp_hit_rate': round(tp_exits / total_trades * 100, 2),
            'sharpe_ratio': round(sharpe, 2),
            'return_pct': round(self.total_pnl / self.position_size_usd * 100, 2)
        }

    def get_results(self):
        basic = {
            'config': self.config_name,
            'trades': len(self.trades),
            'win_rate': 0.0,
            'total_pnl': 0.0,
            'pf': 0.0,
            'dd%': 0.0,
            'ret%': 0.0
        }
        
        if len(self.trades) == 0:
            return basic
        
        wins = sum(1 for t in self.trades if t['pnl'] > 0)
        profit = sum(t['pnl'] for t in self.trades if t['pnl'] > 0)
        loss = abs(sum(t['pnl'] for t in self.trades if t['pnl'] <= 0))
        pf = profit / loss if loss > 0 else 999.0

        basic.update({
            'win_rate': round(wins / len(self.trades) * 100, 1),
            'total_pnl': round(self.total_pnl, 2),
            'pf': round(pf, 2) if pf < 999 else 999,
            'dd%': round(self.max_drawdown / self.position_size_usd * 100, 2),
            'ret%': round(self.total_pnl / self.position_size_usd * 100, 2)
        })
        
        return basic


def run_detailed_backtest():
    print("\n" + "="*100)
    print("ENHANCED ABSORPTION BACKTESTER — DETAILED ANALYSIS".center(100))
    print("="*100 + "\n")

    FILE = 'historical_data.csv'
    if not os.path.exists(FILE):
        print(f"ERROR: {FILE} not found!")
        print("Please run the data downloader script first.")
        return

    # Focus on 8_delta+trend configuration
    config = {
        'name': '8_delta+trend',
        'use_delta_filter': True,
        'min_delta_threshold': 10,
        'use_trend_filter': True,
        'trend_period': 10,
        'min_trend_strength': 0.6
    }

    print(f"Testing Configuration: {config['name']}")
    print(f"  - Delta Filter: Enabled (min threshold: {config['min_delta_threshold']})")
    print(f"  - Trend Filter: Enabled (period: {config['trend_period']}, strength: {config['min_trend_strength']})")
    print(f"\nProcessing data...")

    bt = EnhancedAbsorptionBacktester(
        config_name=config['name'],
        tick_size=0.1,
        timeframe_minutes=15,
        risk_reward=3.0,
        position_size_usd=100,
        **{k: v for k, v in config.items() if k != 'name'}
    )

    CHUNK_SIZE = 500_000
    chunk_num = 0
    
    for chunk in pd.read_csv(
        FILE,
        header=None,
        names=['trade_id', 'price', 'quantity', 'timestamp', 'is_buyer_maker'],
        usecols=[1, 2, 3, 4],
        dtype={'price': float, 'quantity': float, 'timestamp': int, 'is_buyer_maker': bool},
        chunksize=CHUNK_SIZE
    ):
        chunk_num += 1
        print(f"  Processing chunk {chunk_num}... ({len(chunk):,} trades)", end='\r', flush=True)
        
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

    print("\n\n" + "="*100)
    print("BACKTEST RESULTS".center(100))
    print("="*100)
    
    # Get detailed metrics
    metrics = bt.calculate_advanced_metrics()
    
    if metrics:
        print(f"\n📊 OVERALL PERFORMANCE")
        print(f"{'─'*100}")
        print(f"  Total Trades:        {metrics['total_trades']:>8}")
        print(f"  Win Rate:            {metrics['win_rate']:>7.2f}%")
        print(f"  Total P&L:           ${metrics['total_pnl']:>8.2f}")
        print(f"  Return:              {metrics['return_pct']:>7.2f}%")
        print(f"  Profit Factor:       {metrics['profit_factor']:>8.2f}")
        print(f"  Sharpe Ratio:        {metrics['sharpe_ratio']:>8.2f}")
        
        print(f"\n💰 P&L BREAKDOWN")
        print(f"{'─'*100}")
        print(f"  Gross Profit:        ${metrics['gross_profit']:>8.2f}")
        print(f"  Gross Loss:          ${metrics['gross_loss']:>8.2f}")
        print(f"  Average Win:         ${metrics['avg_win']:>8.2f}")
        print(f"  Average Loss:        ${metrics['avg_loss']:>8.2f}")
        print(f"  Expectancy:          ${metrics['expectancy']:>8.2f}")
        print(f"  Avg R-Multiple:      {metrics['avg_r_multiple']:>8.2f}R")
        
        print(f"\n📈 RISK METRICS")
        print(f"{'─'*100}")
        print(f"  Max Drawdown:        {metrics['max_drawdown_pct']:>7.2f}%")
        print(f"  Max Win Streak:      {metrics['max_win_streak']:>8}")
        print(f"  Max Loss Streak:     {metrics['max_loss_streak']:>8}")
        
        print(f"\n⏱️  TIME & EXECUTION")
        print(f"{'─'*100}")
        print(f"  Avg Hold Time:       {metrics['avg_hold_time_hours']:>7.2f} hours")
        print(f"  TP Exits:            {metrics['tp_exits']:>8} ({metrics['tp_hit_rate']:.1f}%)")
        print(f"  SL Exits:            {metrics['sl_exits']:>8} ({100-metrics['tp_hit_rate']:.1f}%)")
        
        print(f"\n📍 DIRECTION ANALYSIS")
        print(f"{'─'*100}")
        print(f"  Long Trades:         {metrics['long_trades']:>8} (Win Rate: {metrics['long_win_rate']:.1f}%)")
        print(f"  Short Trades:        {metrics['short_trades']:>8} (Win Rate: {metrics['short_win_rate']:.1f}%)")
        
        # Save detailed results
        ts = datetime.now().strftime('%Y%m%d_%H%M%S')
        
        # Save trade log
        if bt.trades:
            trades_df = pd.DataFrame(bt.trades)
            trades_df['entry_time_readable'] = pd.to_datetime(trades_df['entry_time'], unit='ms')
            trades_df['exit_time_readable'] = pd.to_datetime(trades_df['exit_time'], unit='ms')
            trades_df.to_csv(f'trade_log_{config["name"]}_{ts}.csv', index=False)
            print(f"\n💾 Trade log saved: trade_log_{config['name']}_{ts}.csv")
        
        # Save equity curve
        if bt.equity_curve:
            equity_df = pd.DataFrame(bt.equity_curve)
            equity_df['timestamp_readable'] = pd.to_datetime(equity_df['timestamp'], unit='ms')
            equity_df.to_csv(f'equity_curve_{config["name"]}_{ts}.csv', index=False)
            print(f"💾 Equity curve saved: equity_curve_{config['name']}_{ts}.csv")
        
        # Save metrics summary
        with open(f'metrics_summary_{config["name"]}_{ts}.json', 'w') as f:
            json.dump({
                'config': config,
                'metrics': metrics,
                'timestamp': ts
            }, f, indent=2)
        print(f"💾 Metrics summary saved: metrics_summary_{config['name']}_{ts}.json")
        
        print("\n" + "="*100)
        print("REAL-WORLD DEPLOYMENT CHECKLIST".center(100))
        print("="*100)
        print("\n✓ Key Metrics for Live Trading:")
        print(f"  1. Win Rate acceptable? {metrics['win_rate']:.1f}% (Target: >45%)")
        print(f"  2. Profit Factor solid? {metrics['profit_factor']:.2f} (Target: >1.5)")
        print(f"  3. Max Drawdown manageable? {metrics['max_drawdown_pct']:.1f}% (Target: <20%)")
        print(f"  4. Expectancy positive? ${metrics['expectancy']:.2f} (Target: >$0)")
        print(f"  5. Sample size sufficient? {metrics['total_trades']} trades (Target: >100)")
        print(f"  6. TP hit rate reasonable? {metrics['tp_hit_rate']:.1f}% (validates R:R ratio)")
        
        print(f"\n⚠️  IMPORTANT CONSIDERATIONS:")
        print(f"  • Backtest uses historical data - slippage/fees not included")
        print(f"  • Real fills may differ from exact TP/SL prices")
        print(f"  • Consider market regime changes and liquidity")
        print(f"  • Start with small position sizes in live trading")
        print(f"  • Monitor actual vs expected performance closely")
        
    else:
        print("\n⚠️  No trades generated. Strategy conditions may be too strict.")

    print("\n" + "="*100 + "\n")

    del bt
    gc.collect()


if __name__ == "__main__":
    run_detailed_backtest()