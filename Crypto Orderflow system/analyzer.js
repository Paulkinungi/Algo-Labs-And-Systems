// State
let selectedTimeframe = '1h';
let selectedFormat = 'csv';
let currentData = null;
let previewChart = null;

// Initialize
document.addEventListener('DOMContentLoaded', () => {
    setupEventListeners();
    setDefaultDates();
    initializePreviewChart();
});

// Setup event listeners
function setupEventListeners() {
    // Timeframe selection
    document.querySelectorAll('.timeframe-option').forEach(btn => {
        btn.addEventListener('click', () => {
            document.querySelectorAll('.timeframe-option').forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
            selectedTimeframe = btn.dataset.value;
        });
    });

    // Quick period buttons
    document.querySelectorAll('.quick-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            document.querySelectorAll('.quick-btn').forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
            document.getElementById('customPeriod').value = btn.dataset.period;
        });
    });

    // Format selection
    document.querySelectorAll('input[name="format"]').forEach(radio => {
        radio.addEventListener('change', (e) => {
            selectedFormat = e.target.value;
        });
    });

    // Generate button
    document.getElementById('generateBtn').addEventListener('click', generateData);

    // Download button
    document.getElementById('downloadBtn').addEventListener('click', downloadData);
}

// Set default dates
function setDefaultDates() {
    const now = new Date();
    const yesterday = new Date(now.getTime() - 24 * 60 * 60 * 1000);
    
    document.getElementById('endDate').value = formatDateTimeLocal(now);
    document.getElementById('startDate').value = formatDateTimeLocal(yesterday);
}

function formatDateTimeLocal(date) {
    const year = date.getFullYear();
    const month = String(date.getMonth() + 1).padStart(2, '0');
    const day = String(date.getDate()).padStart(2, '0');
    const hours = String(date.getHours()).padStart(2, '0');
    const minutes = String(date.getMinutes()).padStart(2, '0');
    return `${year}-${month}-${day}T${hours}:${minutes}`;
}

// Initialize preview chart
function initializePreviewChart() {
    const ctx = document.getElementById('previewChart');
    previewChart = new Chart(ctx, {
        type: 'line',
        data: {
            labels: [],
            datasets: [{
                label: 'Price',
                data: [],
                borderColor: '#00ff88',
                backgroundColor: 'rgba(0, 255, 136, 0.1)',
                borderWidth: 2,
                fill: true,
                tension: 0.4
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { display: false },
                tooltip: {
                    backgroundColor: '#0f1419',
                    titleColor: '#ffffff',
                    bodyColor: '#8b92a0',
                    borderColor: '#1a1f2e',
                    borderWidth: 1
                }
            },
            scales: {
                x: {
                    grid: { color: 'rgba(26, 31, 46, 0.5)' },
                    ticks: { color: '#8b92a0', font: { family: 'JetBrains Mono' } }
                },
                y: {
                    grid: { color: 'rgba(26, 31, 46, 0.5)' },
                    ticks: { color: '#8b92a0', font: { family: 'JetBrains Mono' } }
                }
            }
        }
    });
}

// Generate data
async function generateData() {
    const symbol = document.getElementById('cryptoSelect').value;
    const customPeriod = document.getElementById('customPeriod').value;
    const startDate = document.getElementById('startDate').value;
    const endDate = document.getElementById('endDate').value;

    // Show loading
    document.getElementById('loadingOverlay').style.display = 'flex';
    document.getElementById('resultsPlaceholder').style.display = 'none';

    try {
        // Determine time period
        let since, until;
        if (customPeriod) {
            ({ since, until } = parseCustomPeriod(customPeriod));
        } else if (startDate && endDate) {
            since = new Date(startDate).getTime();
            until = new Date(endDate).getTime();
        } else {
            throw new Error('Please specify a time period');
        }

        // Fetch OHLCV data
        const klinesResponse = await fetch(
            `https://api.binance.com/api/v3/klines?symbol=${symbol}&interval=${selectedTimeframe}&startTime=${since}&endTime=${until}&limit=1000`
        );
        const klines = await klinesResponse.json();

        // Fetch recent trades for order flow
        const tradesResponse = await fetch(
            `https://api.binance.com/api/v3/aggTrades?symbol=${symbol}&startTime=${since}&endTime=${until}&limit=1000`
        );
        const trades = await tradesResponse.json();

        // Process data
        currentData = processData(klines, trades);

        // Update UI
        updateResults(currentData);
        
        // Hide loading
        document.getElementById('loadingOverlay').style.display = 'none';
        document.getElementById('resultsContent').style.display = 'block';

    } catch (error) {
        console.error('Error generating data:', error);
        alert('Error fetching data: ' + error.message);
        document.getElementById('loadingOverlay').style.display = 'none';
        document.getElementById('resultsPlaceholder').style.display = 'flex';
    }
}

// Parse custom period
function parseCustomPeriod(period) {
    const now = Date.now();
    
    // Relative time (e.g., 30m, 2h, 3d)
    const relativeMatch = period.match(/^(\d+)([mhd])$/);
    if (relativeMatch) {
        const amount = parseInt(relativeMatch[1]);
        const unit = relativeMatch[2];
        let milliseconds = 0;
        
        if (unit === 'm') milliseconds = amount * 60 * 1000;
        else if (unit === 'h') milliseconds = amount * 60 * 60 * 1000;
        else if (unit === 'd') milliseconds = amount * 24 * 60 * 60 * 1000;
        
        return { since: now - milliseconds, until: now };
    }
    
    // Date range (YYYY-MM-DD:YYYY-MM-DD)
    if (period.includes(':')) {
        const parts = period.split(':');
        return {
            since: new Date(parts[0]).getTime(),
            until: new Date(parts[1]).getTime()
        };
    }
    
    // Single date
    const date = new Date(period);
    return {
        since: date.getTime(),
        until: now
    };
}

// Process data
function processData(klines, trades) {
    const data = {
        candles: [],
        trades: [],
        stats: {
            totalCandles: klines.length,
            totalTrades: trades.length,
            buyVolume: 0,
            sellVolume: 0,
            netDelta: 0,
            timeRange: ''
        }
    };

    // Process candles
    klines.forEach(kline => {
        data.candles.push({
            timestamp: new Date(kline[0]),
            open: parseFloat(kline[1]),
            high: parseFloat(kline[2]),
            low: parseFloat(kline[3]),
            close: parseFloat(kline[4]),
            volume: parseFloat(kline[5])
        });
    });

    // Process trades
    trades.forEach(trade => {
        const isBuy = !trade.m; // m = true means sell
        const amount = parseFloat(trade.q);
        
        if (isBuy) {
            data.stats.buyVolume += amount;
        } else {
            data.stats.sellVolume += amount;
        }
        
        data.trades.push({
            timestamp: new Date(trade.T),
            price: parseFloat(trade.p),
            amount: amount,
            side: isBuy ? 'buy' : 'sell',
            total: parseFloat(trade.p) * amount
        });
    });

    data.stats.netDelta = data.stats.buyVolume - data.stats.sellVolume;
    
    if (data.candles.length > 0) {
        const start = data.candles[0].timestamp;
        const end = data.candles[data.candles.length - 1].timestamp;
        data.stats.timeRange = `${start.toLocaleDateString()} - ${end.toLocaleDateString()}`;
    }

    return data;
}

// Update results
function updateResults(data) {
    // Update stats
    document.getElementById('statCandles').textContent = data.stats.totalCandles.toLocaleString();
    document.getElementById('statTrades').textContent = data.stats.totalTrades.toLocaleString();
    document.getElementById('statBuyVol').textContent = data.stats.buyVolume.toFixed(2);
    document.getElementById('statSellVol').textContent = data.stats.sellVolume.toFixed(2);
    document.getElementById('statDelta').textContent = data.stats.netDelta.toFixed(2);
    document.getElementById('statRange').textContent = data.stats.timeRange;

    // Color delta
    const deltaEl = document.getElementById('statDelta');
    deltaEl.style.color = data.stats.netDelta >= 0 ? '#00ff88' : '#ff0055';

    // Update table preview
    const table = document.getElementById('dataPreview');
    table.innerHTML = `
        <thead>
            <tr>
                <th>Timestamp</th>
                <th>Open</th>
                <th>High</th>
                <th>Low</th>
                <th>Close</th>
                <th>Volume</th>
            </tr>
        </thead>
        <tbody>
            ${data.candles.slice(0, 10).map(candle => `
                <tr>
                    <td>${candle.timestamp.toLocaleString()}</td>
                    <td>${candle.open.toFixed(2)}</td>
                    <td>${candle.high.toFixed(2)}</td>
                    <td>${candle.low.toFixed(2)}</td>
                    <td>${candle.close.toFixed(2)}</td>
                    <td>${candle.volume.toFixed(2)}</td>
                </tr>
            `).join('')}
        </tbody>
    `;

    // Update chart
    const labels = data.candles.map(c => c.timestamp.toLocaleTimeString());
    const prices = data.candles.map(c => c.close);
    
    previewChart.data.labels = labels;
    previewChart.data.datasets[0].data = prices;
    previewChart.update();
}

// Download data
function downloadData() {
    if (!currentData) return;

    const symbol = document.getElementById('cryptoSelect').value;
    const timestamp = new Date().toISOString().split('T')[0];
    
    let content, filename, mimeType;

    if (selectedFormat === 'csv') {
        content = convertToCSV(currentData);
        filename = `orderflow_${symbol}_${selectedTimeframe}_${timestamp}.csv`;
        mimeType = 'text/csv';
    } else if (selectedFormat === 'json') {
        content = JSON.stringify(currentData, null, 2);
        filename = `orderflow_${symbol}_${selectedTimeframe}_${timestamp}.json`;
        mimeType = 'application/json';
    } else if (selectedFormat === 'excel') {
        // For Excel, we'll use CSV format (browsers don't support direct XLSX generation easily)
        content = convertToCSV(currentData);
        filename = `orderflow_${symbol}_${selectedTimeframe}_${timestamp}.csv`;
        mimeType = 'text/csv';
        alert('Note: Excel format will download as CSV. Open with Excel for best results.');
    }

    // Create download
    const blob = new Blob([content], { type: mimeType });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
}

// Convert to CSV
function convertToCSV(data) {
    let csv = 'Timestamp,Open,High,Low,Close,Volume\n';
    
    data.candles.forEach(candle => {
        csv += `${candle.timestamp.toISOString()},${candle.open},${candle.high},${candle.low},${candle.close},${candle.volume}\n`;
    });
    
    csv += '\n\nTrades\n';
    csv += 'Timestamp,Price,Amount,Side,Total\n';
    
    data.trades.forEach(trade => {
        csv += `${trade.timestamp.toISOString()},${trade.price},${trade.amount},${trade.side},${trade.total}\n`;
    });
    
    csv += '\n\nStatistics\n';
    csv += `Total Candles,${data.stats.totalCandles}\n`;
    csv += `Total Trades,${data.stats.totalTrades}\n`;
    csv += `Buy Volume,${data.stats.buyVolume}\n`;
    csv += `Sell Volume,${data.stats.sellVolume}\n`;
    csv += `Net Delta,${data.stats.netDelta}\n`;
    
    return csv;
}
