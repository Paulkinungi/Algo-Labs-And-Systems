import pandas as pd
import numpy as np
import yfinance as yf
from scipy.signal import find_peaks
from datetime import datetime
import warnings
warnings.filterwarnings('ignore')

# =============================
# 1. CONFIGURATION - EASILY ADJUST HERE
# =============================

# SYMBOLS TO TEST - Add or remove pairs as needed
SYMBOLS = [
    "EURUSD=X",
    "GBPUSD=X",
    "USDJPY=X",
    "AUDUSD=X",
    "USDCAD=X",
    "NZDUSD=X",
    "USDCHF=X"
]

# TIMEFRAMES TO TEST - Add or remove timeframes
# Options: 1m, 2m, 5m, 15m, 30m, 60m, 90m, 1h, 1d, 5d, 1wk, 1mo, 3mo
# NOTE: Yahoo Finance limits intraday data (< 1d) to 60 days max
TIMEFRAMES = [
    "1h",
    "4h",
    "1d"
]

# DATA PERIOD - Will auto-adjust for intraday timeframes
# For hourly/minute data: max 60 days
# For daily+: 1d, 5d, 1mo, 3mo, 6mo, 1y, 2y, 5y, 10y, ytd, max
PERIOD = "2y"  # Used for daily+ timeframes

# TECHNICAL PARAMETERS
RSI_PERIOD = 14
LOOKBACK = 100
MIN_PEAK_DISTANCE = 5
PRICE_PEAK_PROMINENCE_PCT = 0.01  # 1% of price range
RSI_PEAK_PROMINENCE = 2.0

# RISK MANAGEMENT
RISK_REWARD_RATIO = 3.0
STOP_LOSS_PERCENT = 0.02
TRANSACTION_FEE = 0.0005
MIN_RSI_OVERSOLD = 35
MAX_RSI_OVERBOUGHT = 65
MIN_DIVERGENCE_STRENGTH = 0.05


# =============================
# 2. DATA DOWNLOAD
# =============================
def get_period_for_interval(interval, default_period):
    """Adjust period based on interval due to Yahoo Finance limitations"""
    intraday_intervals = ['1m', '2m', '5m', '15m', '30m', '60m', '90m', '1h', '4h']
    
    if interval in intraday_intervals:
        # Yahoo limits intraday data to 60 days for forex
        return "60d"
    else:
        # Daily and above can use longer periods
        return default_period


def get_data(symbol, interval, period):
    """Download and prepare data with error handling"""
    try:
        # Adjust period for intraday intervals
        actual_period = get_period_for_interval(interval, period)
        
        print(f"  Downloading {symbol} ({interval}, {actual_period})...", end=" ")
        df = yf.download(symbol, interval=interval, period=actual_period, progress=False)
        
        if df.empty:
            print("✗ No data")
            return None
        
        # Handle MultiIndex columns
        if isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.droplevel(1)
        
        df = df.rename(columns=str.lower)
        df = df[["open", "high", "low", "close", "volume"]]
        df.dropna(inplace=True)
        
        print(f"✓ {len(df)} candles")
        return df
    
    except Exception as e:
        print(f"✗ Error: {str(e)[:50]}")
        return None


# =============================
# 3. TECHNICAL INDICATORS
# =============================
def calculate_rsi(prices, period=14):
    """Calculate RSI with proper initialization"""
    delta = prices.diff()
    gain = delta.where(delta > 0, 0)
    loss = -delta.where(delta < 0, 0)
    
    avg_gain = gain.ewm(span=period, adjust=False).mean()
    avg_loss = loss.ewm(span=period, adjust=False).mean()
    
    rs = avg_gain / avg_loss
    rsi = 100 - (100 / (1 + rs))
    return rsi


def calculate_atr(df, period=14):
    """Calculate Average True Range"""
    high = df['high']
    low = df['low']
    close = df['close']
    
    tr1 = high - low
    tr2 = abs(high - close.shift())
    tr3 = abs(low - close.shift())
    
    tr = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
    atr = tr.ewm(span=period, adjust=False).mean()
    return atr


def detect_peaks_realtime(series, distance=10, prominence=None):
    """Detect peaks without lookahead bias - adaptive prominence"""
    if isinstance(series, pd.Series):
        arr = series.values.flatten()
    else:
        arr = np.array(series).flatten()
    
    if prominence is None:
        data_range = arr.max() - arr.min()
        prominence = data_range * 0.01
    
    peaks, _ = find_peaks(arr, distance=distance, prominence=prominence)
    troughs, _ = find_peaks(-arr, distance=distance, prominence=prominence)
    return peaks, troughs


def find_rsi_divergences(prices, rsi, lookback=100):
    """Find divergences with strength validation"""
    if len(prices) < lookback:
        return {'bullish': False, 'bearish': False, 'strength': 0}
    
    recent_prices = prices.iloc[-lookback:]
    recent_rsi = rsi.iloc[-lookback:]
    
    price_range = recent_prices.max() - recent_prices.min()
    price_prominence = price_range * PRICE_PEAK_PROMINENCE_PCT
    
    price_peaks, price_troughs = detect_peaks_realtime(
        recent_prices, 
        distance=MIN_PEAK_DISTANCE,
        prominence=price_prominence
    )
    rsi_peaks, rsi_troughs = detect_peaks_realtime(
        recent_rsi,
        distance=MIN_PEAK_DISTANCE,
        prominence=RSI_PEAK_PROMINENCE
    )
    
    signals = {'bullish': False, 'bearish': False, 'strength': 0}
    
    # Bullish divergence
    if len(price_troughs) >= 2 and len(rsi_troughs) >= 2:
        pt_last, pt_prev = price_troughs[-1], price_troughs[-2]
        rt_last, rt_prev = rsi_troughs[-1], rsi_troughs[-2]
        
        price_diff = recent_prices.iloc[pt_last] - recent_prices.iloc[pt_prev]
        rsi_diff = recent_rsi.iloc[rt_last] - recent_rsi.iloc[rt_prev]
        
        if price_diff < 0 and rsi_diff > 0:
            strength = abs(rsi_diff / recent_rsi.iloc[rt_prev])
            if strength >= MIN_DIVERGENCE_STRENGTH:
                signals['bullish'] = True
                signals['strength'] = strength
    
    # Bearish divergence
    if len(price_peaks) >= 2 and len(rsi_peaks) >= 2:
        pp_last, pp_prev = price_peaks[-1], price_peaks[-2]
        rp_last, rp_prev = rsi_peaks[-1], rsi_peaks[-2]
        
        price_diff = recent_prices.iloc[pp_last] - recent_prices.iloc[pp_prev]
        rsi_diff = recent_rsi.iloc[rp_last] - recent_rsi.iloc[rp_prev]
        
        if price_diff > 0 and rsi_diff < 0:
            strength = abs(rsi_diff / recent_rsi.iloc[rp_prev])
            if strength >= MIN_DIVERGENCE_STRENGTH:
                signals['bearish'] = True
                signals['strength'] = strength
    
    return signals


# =============================
# 4. BACKTEST ENGINE
# =============================
def backtest(df, symbol, interval):
    """Backtest with realistic risk management"""
    df["rsi"] = calculate_rsi(df["close"], RSI_PERIOD)
    df["atr"] = calculate_atr(df, 14)
    
    position = 0
    entry_price = 0
    stop_loss = 0
    take_profit = 0
    entry_time = None
    
    trades = []
    equity_curve = [1.0]
    equity = 1.0
    
    for i in range(LOOKBACK + RSI_PERIOD, len(df)):
        current_price = df["close"].iloc[i]
        current_time = df.index[i]
        current_rsi = df["rsi"].iloc[i]
        
        signals = find_rsi_divergences(
            df["close"].iloc[:i+1],
            df["rsi"].iloc[:i+1],
            LOOKBACK
        )
        
        # MANAGE OPEN POSITIONS
        if position != 0:
            # Check stop loss
            if position == 1 and current_price <= stop_loss:
                pnl = (stop_loss / entry_price) * (1 - TRANSACTION_FEE)
                equity *= pnl
                trades.append({
                    'entry_time': entry_time,
                    'exit_time': current_time,
                    'type': 'LONG',
                    'entry_price': entry_price,
                    'exit_price': stop_loss,
                    'exit_reason': 'STOP_LOSS',
                    'pnl': pnl,
                    'pnl_pct': (pnl - 1) * 100
                })
                position = 0
                
            elif position == -1 and current_price >= stop_loss:
                pnl = (entry_price / stop_loss) * (1 - TRANSACTION_FEE)
                equity *= pnl
                trades.append({
                    'entry_time': entry_time,
                    'exit_time': current_time,
                    'type': 'SHORT',
                    'entry_price': entry_price,
                    'exit_price': stop_loss,
                    'exit_reason': 'STOP_LOSS',
                    'pnl': pnl,
                    'pnl_pct': (pnl - 1) * 100
                })
                position = 0
            
            # Check take profit
            elif position == 1 and current_price >= take_profit:
                pnl = (take_profit / entry_price) * (1 - TRANSACTION_FEE)
                equity *= pnl
                trades.append({
                    'entry_time': entry_time,
                    'exit_time': current_time,
                    'type': 'LONG',
                    'entry_price': entry_price,
                    'exit_price': take_profit,
                    'exit_reason': 'TAKE_PROFIT',
                    'pnl': pnl,
                    'pnl_pct': (pnl - 1) * 100
                })
                position = 0
                
            elif position == -1 and current_price <= take_profit:
                pnl = (entry_price / take_profit) * (1 - TRANSACTION_FEE)
                equity *= pnl
                trades.append({
                    'entry_time': entry_time,
                    'exit_time': current_time,
                    'type': 'SHORT',
                    'entry_price': entry_price,
                    'exit_price': take_profit,
                    'exit_reason': 'TAKE_PROFIT',
                    'pnl': pnl,
                    'pnl_pct': (pnl - 1) * 100
                })
                position = 0
        
        # ENTRY LOGIC
        if position == 0:
            if signals['bullish'] and current_rsi < MIN_RSI_OVERSOLD:
                position = 1
                entry_price = current_price
                entry_time = current_time
                
                stop_distance = entry_price * STOP_LOSS_PERCENT
                stop_loss = entry_price - stop_distance
                take_profit = entry_price + (stop_distance * RISK_REWARD_RATIO)
            
            elif signals['bearish'] and current_rsi > MAX_RSI_OVERBOUGHT:
                position = -1
                entry_price = current_price
                entry_time = current_time
                
                stop_distance = entry_price * STOP_LOSS_PERCENT
                stop_loss = entry_price + stop_distance
                take_profit = entry_price - (stop_distance * RISK_REWARD_RATIO)
        
        equity_curve.append(equity)
    
    # Close open position
    if position != 0:
        if position == 1:
            pnl = (current_price / entry_price) * (1 - TRANSACTION_FEE)
        else:
            pnl = (entry_price / current_price) * (1 - TRANSACTION_FEE)
        
        equity *= pnl
        trades.append({
            'entry_time': entry_time,
            'exit_time': current_time,
            'type': 'LONG' if position == 1 else 'SHORT',
            'entry_price': entry_price,
            'exit_price': current_price,
            'exit_reason': 'END_OF_DATA',
            'pnl': pnl,
            'pnl_pct': (pnl - 1) * 100
        })
    
    return equity, trades, equity_curve


# =============================
# 5. PERFORMANCE ANALYSIS
# =============================
def analyze_results(equity, trades, symbol, interval):
    """Calculate performance metrics"""
    if not trades:
        return None
    
    df_trades = pd.DataFrame(trades)
    
    total_trades = len(df_trades)
    winning_trades = df_trades[df_trades['pnl'] > 1]
    losing_trades = df_trades[df_trades['pnl'] <= 1]
    
    wins = len(winning_trades)
    losses = len(losing_trades)
    win_rate = (wins / total_trades * 100) if total_trades > 0 else 0
    
    avg_win = winning_trades['pnl_pct'].mean() if wins > 0 else 0
    avg_loss = losing_trades['pnl_pct'].mean() if losses > 0 else 0
    best_trade = df_trades['pnl_pct'].max()
    worst_trade = df_trades['pnl_pct'].min()
    
    gross_profit = winning_trades['pnl_pct'].sum() if wins > 0 else 0
    gross_loss = abs(losing_trades['pnl_pct'].sum()) if losses > 0 else 0
    profit_factor = gross_profit / gross_loss if gross_loss > 0 else float('inf')
    
    return {
        'symbol': symbol,
        'interval': interval,
        'total_return': (equity - 1) * 100,
        'final_equity': equity,
        'total_trades': total_trades,
        'wins': wins,
        'losses': losses,
        'win_rate': win_rate,
        'profit_factor': profit_factor,
        'avg_win': avg_win,
        'avg_loss': avg_loss,
        'best_trade': best_trade,
        'worst_trade': worst_trade
    }


# =============================
# 6. MAIN EXECUTION
# =============================
def run_backtest(symbol, interval):
    """Run backtest for a single symbol and timeframe"""
    df = get_data(symbol, interval, PERIOD)
    
    if df is None or len(df) < LOOKBACK + RSI_PERIOD:
        return None
    
    equity, trades, equity_curve = backtest(df, symbol, interval)
    results = analyze_results(equity, trades, symbol, interval)
    
    return results


def main():
    """Run backtests for all symbols and timeframes"""
    print("\n" + "="*70)
    print("RSI DIVERGENCE TRADING SYSTEM - MULTI-PAIR BACKTEST")
    print("="*70)
    print(f"Started at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"\nTesting {len(SYMBOLS)} pairs across {len(TIMEFRAMES)} timeframes")
    print(f"Period: {PERIOD} (auto-adjusted to 60d for intraday intervals)")
    print("="*70)
    
    all_results = []
    
    for symbol in SYMBOLS:
        print(f"\n📊 Testing {symbol}:")
        
        for interval in TIMEFRAMES:
            result = run_backtest(symbol, interval)
            if result:
                all_results.append(result)
    
    # Summary table
    if all_results:
        print("\n" + "="*70)
        print("RESULTS SUMMARY")
        print("="*70)
        
        df_results = pd.DataFrame(all_results)
        df_results = df_results.sort_values('total_return', ascending=False)
        
        print(f"\n{'Symbol':<12} {'TF':<6} {'Return':<10} {'Trades':<8} {'Win%':<8} {'PF':<8}")
        print("-"*70)
        
        for _, row in df_results.iterrows():
            print(f"{row['symbol']:<12} {row['interval']:<6} "
                  f"{row['total_return']:>+7.2f}%  "
                  f"{row['total_trades']:<8} "
                  f"{row['win_rate']:<7.1f}% "
                  f"{row['profit_factor']:<7.2f}")
        
        # Best performers
        print("\n" + "="*70)
        print("TOP 5 PERFORMERS")
        print("="*70)
        
        for i, row in df_results.head(5).iterrows():
            print(f"\n{i+1}. {row['symbol']} ({row['interval']})")
            print(f"   Return: {row['total_return']:+.2f}% | "
                  f"Trades: {row['total_trades']} | "
                  f"Win Rate: {row['win_rate']:.1f}%")
            print(f"   Profit Factor: {row['profit_factor']:.2f} | "
                  f"Avg Win: +{row['avg_win']:.2f}% | "
                  f"Avg Loss: {row['avg_loss']:.2f}%")
        
        # Overall statistics
        print("\n" + "="*70)
        print("OVERALL STATISTICS")
        print("="*70)
        print(f"Total Configurations Tested: {len(df_results)}")
        print(f"Profitable Configurations: {len(df_results[df_results['total_return'] > 0])} "
              f"({len(df_results[df_results['total_return'] > 0])/len(df_results)*100:.1f}%)")
        print(f"Average Return: {df_results['total_return'].mean():+.2f}%")
        print(f"Best Return: {df_results['total_return'].max():+.2f}% "
              f"({df_results.loc[df_results['total_return'].idxmax(), 'symbol']} "
              f"{df_results.loc[df_results['total_return'].idxmax(), 'interval']})")
        print(f"Worst Return: {df_results['total_return'].min():+.2f}% "
              f"({df_results.loc[df_results['total_return'].idxmin(), 'symbol']} "
              f"{df_results.loc[df_results['total_return'].idxmin(), 'interval']})")
        
    else:
        print("\n⚠ No successful backtests completed!")
        print("\nTroubleshooting:")
        print("  - For intraday data (1h, 4h, etc.), Yahoo limits to 60 days")
        print("  - For daily data (1d, 1wk), you can use up to 10+ years")
        print("  - Try using '1d' timeframe for longer historical testing")
    
    print("\n" + "="*70)
    print(f"Completed at: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("="*70 + "\n")


if __name__ == "__main__":
    main()