# CryptoFlow Analytics

A professional full-stack cryptocurrency order flow analysis platform with real-time data from Binance Exchange.

![CryptoFlow Analytics](https://img.shields.io/badge/Status-Live-brightgreen) ![Data Source](https://img.shields.io/badge/Data-Binance%20API-yellow) ![License](https://img.shields.io/badge/License-MIT-blue)

## 🚀 Features

### Web Application
- **Real-Time Dashboard**: Live order flow analysis with WebSocket streaming
- **Multi-Asset Support**: Track BTC, ETH, SOL, BNB, XRP, ADA, DOGE, AVAX
- **Advanced Charts**: Price, cumulative delta, volume analysis, order book visualization
- **Historical Analyzer**: Generate and export custom historical data
- **Professional Design**: Futuristic UI with Orbitron + JetBrains Mono fonts
- **Fully Responsive**: Mobile-first design that adapts to all screen sizes

### Python CLI Tool
- **Data Extraction**: Fetch OHLCV and trade data from Binance
- **Order Flow Metrics**: Calculate buy/sell volume, cumulative delta
- **Multiple Formats**: Export to CSV, JSON, Excel
- **Flexible Time Ranges**: Support for relative and absolute time periods
- **Command-Line Interface**: Both interactive and argument-based modes

## 🔴 LIVE DATA

All data is fetched **in real-time** from Binance's public API. No mock or simulated data is used.

- **Live prices** (~$80,000+ for BTC)
- **Actual order book** depth and spread
- **Real recent trades** with buy/sell classification
- **Genuine order flow** calculated from live trades

## 📁 Project Structure

```
CryptoFlow-Analytics/
├── index.html              # Landing page
├── dashboard.html          # Real-time dashboard
├── analyzer.html           # Historical data analyzer
├── docs.html               # Documentation page
├── styles.css              # Global styles
├── dashboard.css           # Dashboard-specific styles
├── analyzer.css            # Analyzer-specific styles
├── docs.css                # Documentation styles
├── landing.js              # Landing page functionality
├── dashboard.js            # Dashboard with WebSocket integration
├── analyzer.js             # Analyzer data fetching
├── docs.js                 # Documentation navigation
├── crypto_orderflow.py     # Python CLI tool
└── README.md               # This file
```

## 🖥️ Web Application Setup

### Prerequisites
- Modern web browser (Chrome, Firefox, Safari, Edge)
- Internet connection

### Quick Start

1. **Clone or download** this repository

2. **Open** `index.html` in your browser
   - No build process required
   - No dependencies to install
   - Works directly from file system

3. **Navigate** through the pages:
   - **Home**: Feature overview and live price tickers
   - **Dashboard**: Real-time order flow analysis
   - **Analyzer**: Generate historical data
   - **Docs**: Complete documentation

### Deployment

#### GitHub Pages
```bash
# Push to GitHub
git add .
git commit -m "Initial commit"
git push origin main

# Enable GitHub Pages in repository settings
# Set source to 'main' branch and '/' (root) folder
```

#### Netlify / Vercel
Simply drag and drop the folder or connect your GitHub repository for automatic deployments.

#### Traditional Web Hosting
Upload all files to your web server's public directory via FTP or file manager.

## 🐍 Python Script Setup

### Prerequisites
- Python 3.8 or higher
- pip package manager

### Installation

1. **Install dependencies**:
```bash
pip install ccxt pandas openpyxl --break-system-packages
```

Or create a virtual environment:
```bash
python -m venv .venv
source .venv/bin/activate  # On Windows: .venv\Scripts\activate
pip install ccxt pandas openpyxl
```

### Usage

#### Interactive Mode
```bash
python crypto_orderflow.py
```

Follow the prompts to select cryptocurrency, timeframe, and time period.

#### Command-Line Mode

**Basic example:**
```bash
python crypto_orderflow.py --symbol BTC/USDT --timeframe 1h --period 2h
```

**Specific date range:**
```bash
python crypto_orderflow.py \
  --symbol ETH/USDT \
  --timeframe 15m \
  --period "2024-01-15 09:30:2024-01-15 16:30" \
  --format json
```

**Export to Excel:**
```bash
python crypto_orderflow.py \
  --symbol SOL/USDT \
  --timeframe 5m \
  --period 1d \
  --output analysis.xlsx \
  --format excel
```

### Available Parameters

| Parameter | Description | Example |
|-----------|-------------|---------|
| `--symbol` | Trading pair | `BTC/USDT`, `ETH/USDT` |
| `--timeframe` | Candle interval | `1m`, `5m`, `15m`, `30m`, `1h`, `4h`, `1d` |
| `--period` | Time range | `30m`, `2h`, `3d`, `2024-01-15:2024-01-20` |
| `--format` | Export format | `csv`, `json`, `excel` |
| `--output` | Output filename | `my_data.csv` |
| `--exchange` | Exchange name | `binance` (default) |

### Time Period Formats

```bash
# Relative time (from now)
30m          # Last 30 minutes
2h           # Last 2 hours
3d           # Last 3 days

# Date range
2024-01-15:2024-01-20

# Date + Time range
"2024-01-15 09:30:2024-01-15 16:30"

# Time only (today)
09:30:16:30
```

## 📊 Understanding Order Flow

### Cumulative Delta
The running sum of buy volume minus sell volume. Shows net institutional pressure:

- **Rising delta** = Accumulation (buying pressure)
- **Falling delta** = Distribution (selling pressure)
- **Divergence from price** = Potential reversal signal

### Volume Analysis
Separate buy and sell volume to identify:
- Aggressive buying vs selling
- Volume imbalances at key levels
- Institutional footprints

### Order Book Depth
Live visualization of:
- Top 20 bid/ask levels
- Liquidity clusters
- Support/resistance zones
- Bid-ask spread

## 🎨 Design System

### Colors
- **Primary**: `#00ff88` (Vibrant Green)
- **Secondary**: `#0a84ff` (Blue)
- **Accent**: `#ff0055` (Red)
- **Background**: `#0a0e14` (Dark)

### Typography
- **Display Font**: Orbitron (headings, numbers, UI)
- **Body Font**: JetBrains Mono (body text, code)

### Key Features
- Gradient mesh backgrounds
- Animated gradient orbs
- Real-time chart rendering
- Smooth scroll animations
- Interactive components

## 🔧 Troubleshooting

### Python Script Issues

**Import Error:**
```bash
# Make sure dependencies are installed
pip install ccxt pandas openpyxl --break-system-packages
```

**Pandas Deprecation Warnings:**
The fixed script uses proper pandas frequency strings (`1min`, `1h`, etc.) to avoid deprecation warnings.

**Network Errors:**
- Check internet connection
- Binance API might be temporarily unavailable
- Rate limits: Script includes automatic rate limiting

### Web Application Issues

**Charts not loading:**
- Ensure Chart.js CDN is accessible
- Check browser console for errors
- Verify internet connection for live data

**WebSocket disconnection:**
- Dashboard automatically reconnects
- Check network stability
- Binance WebSocket might be temporarily down

## 📈 Examples

### Find Accumulation Zones
1. Open Dashboard
2. Select cryptocurrency (e.g., BTC)
3. Switch to 1h or 4h timeframe
4. Look for rising cumulative delta during price consolidation
5. Rising delta + flat price = Strong accumulation

### Export Intraday Data
```bash
python crypto_orderflow.py \
  --symbol BTC/USDT \
  --timeframe 5m \
  --period "2024-01-15 09:30:2024-01-15 16:30" \
  --format csv
```

### Backtest Strategy
```bash
python crypto_orderflow.py \
  --symbol ETH/USDT \
  --timeframe 1h \
  --period 30d \
  --format json \
  --output eth_backtest.json
```

## 🔗 API Reference

### Binance Public Endpoints Used
- `/api/v3/ticker/24hr` - 24-hour ticker data
- `/api/v3/klines` - OHLCV candlestick data
- `/api/v3/aggTrades` - Aggregated trade data
- `/api/v3/depth` - Order book snapshot
- WebSocket: `wss://stream.binance.com:9443/ws/` - Real-time streams

**No API key required** - All endpoints are public market data.

## 📝 Data Formats

### CSV Export
```csv
timestamp,open,high,low,close,volume,buy_volume,sell_volume,delta
2024-01-15 10:00:00,43250.00,43350.00,43200.00,43300.00,125.5,65.2,60.3,4.9
```

### JSON Export
```json
{
  "candles": [
    {
      "timestamp": "2024-01-15T10:00:00Z",
      "open": 43250.00,
      "high": 43350.00,
      "low": 43200.00,
      "close": 43300.00,
      "volume": 125.5,
      "buy_volume": 65.2,
      "sell_volume": 60.3,
      "delta": 4.9
    }
  ],
  "stats": {
    "total_buy_volume": 1250.5,
    "total_sell_volume": 1180.2,
    "net_delta": 70.3
  }
}
```

## 🤝 Contributing

Contributions are welcome! Please feel free to submit pull requests.

## 📄 License

MIT License - Feel free to use this project for personal or commercial purposes.

## ⚠️ Disclaimer

This tool is for educational and analysis purposes only. Cryptocurrency trading carries significant risk. Always do your own research and never invest more than you can afford to lose.

## 🙏 Acknowledgments

- Data provided by [Binance API](https://binance-docs.github.io/apidocs/)
- Charts powered by [Chart.js](https://www.chartjs.org/)
- Exchange connectivity via [CCXT](https://github.com/ccxt/ccxt)

---

**Made with ⚡ by CryptoFlow Analytics Team**

For documentation, visit the Docs page in the web application.
