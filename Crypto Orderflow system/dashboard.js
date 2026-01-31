// Global state
let currentSymbol = 'BTCUSDT';
let currentTimeframe = '15m';
let ws = null;
let charts = {};
let orderbookData = { bids: [], asks: [] };
let tradesData = [];
let buyVolume = 0;
let sellVolume = 0;

// Initialize dashboard
document.addEventListener('DOMContentLoaded', () => {
    initializeCharts();
    fetchInitialData();
    connectWebSocket();
    setupEventListeners();
    updatePrices();
    setInterval(updatePrices, 10000);
});

// Initialize all charts
function initializeCharts() {
    const chartConfig = {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
            legend: { display: false },
            tooltip: {
                backgroundColor: '#0f1419',
                titleColor: '#ffffff',
                bodyColor: '#8b92a0',
                borderColor: '#1a1f2e',
                borderWidth: 1,
                titleFont: { family: 'JetBrains Mono' },
                bodyFont: { family: 'JetBrains Mono' }
            }
        },
        scales: {
            x: {
                grid: { color: 'rgba(26, 31, 46, 0.5)', drawBorder: false },
                ticks: { color: '#8b92a0', font: { family: 'JetBrains Mono', size: 10 } }
            },
            y: {
                grid: { color: 'rgba(26, 31, 46, 0.5)', drawBorder: false },
                ticks: { color: '#8b92a0', font: { family: 'JetBrains Mono', size: 10 } }
            }
        }
    };

    // Price Chart
    charts.price = new Chart(document.getElementById('priceChart'), {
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
        options: chartConfig
    });

    // Delta Chart
    charts.delta = new Chart(document.getElementById('deltaChart'), {
        type: 'line',
        data: {
            labels: [],
            datasets: [{
                label: 'Cumulative Delta',
                data: [],
                borderColor: '#0a84ff',
                backgroundColor: 'rgba(10, 132, 255, 0.1)',
                borderWidth: 2,
                fill: true,
                tension: 0.4
            }]
        },
        options: chartConfig
    });

    // Volume Chart
    charts.volume = new Chart(document.getElementById('volumeChart'), {
        type: 'bar',
        data: {
            labels: [],
            datasets: [
                {
                    label: 'Buy Volume',
                    data: [],
                    backgroundColor: 'rgba(0, 255, 136, 0.6)',
                },
                {
                    label: 'Sell Volume',
                    data: [],
                    backgroundColor: 'rgba(255, 0, 85, 0.6)',
                }
            ]
        },
        options: {
            ...chartConfig,
            scales: {
                ...chartConfig.scales,
                x: { ...chartConfig.scales.x, stacked: false },
                y: { ...chartConfig.scales.y, stacked: false }
            }
        }
    });
}

// Fetch initial historical data
async function fetchInitialData() {
    try {
        // Fetch klines for price chart
        const klinesResponse = await fetch(
            `https://api.binance.com/api/v3/klines?symbol=${currentSymbol}&interval=${currentTimeframe}&limit=50`
        );
        const klines = await klinesResponse.json();
        
        const labels = [];
        const prices = [];
        
        klines.forEach(kline => {
            const time = new Date(kline[0]);
            labels.push(time.toLocaleTimeString());
            prices.push(parseFloat(kline[4])); // Close price
        });
        
        charts.price.data.labels = labels;
        charts.price.data.datasets[0].data = prices;
        charts.price.update('none');
        
        // Generate mock delta data (real delta requires trades aggregation)
        const deltaData = generateCumulativeDelta(prices.length);
        charts.delta.data.labels = labels;
        charts.delta.data.datasets[0].data = deltaData;
        charts.delta.update('none');
        
        // Generate mock volume data
        const { buyVol, sellVol } = generateVolumeData(prices.length);
        charts.volume.data.labels = labels;
        charts.volume.data.datasets[0].data = buyVol;
        charts.volume.data.datasets[1].data = sellVol;
        charts.volume.update('none');
        
    } catch (error) {
        console.error('Error fetching initial data:', error);
    }
}

// Connect to Binance WebSocket
function connectWebSocket() {
    if (ws) {
        ws.close();
    }
    
    const symbol = currentSymbol.toLowerCase();
    ws = new WebSocket(`wss://stream.binance.com:9443/ws/${symbol}@ticker/${symbol}@depth20@1000ms/${symbol}@aggTrade`);
    
    ws.onmessage = (event) => {
        const data = JSON.parse(event.data);
        
        if (data.e === '24hrTicker') {
            updateTickerData(data);
        } else if (data.e === 'depthUpdate' || data.lastUpdateId) {
            updateOrderBook(data);
        } else if (data.e === 'aggTrade') {
            updateTrades(data);
        }
    };
    
    ws.onerror = (error) => {
        console.error('WebSocket error:', error);
    };
    
    ws.onclose = () => {
        console.log('WebSocket closed, reconnecting...');
        setTimeout(connectWebSocket, 5000);
    };
}

// Update ticker data
function updateTickerData(data) {
    document.getElementById('currentPrice').textContent = '$' + parseFloat(data.c).toLocaleString('en-US', {
        minimumFractionDigits: 2,
        maximumFractionDigits: 2
    });
    
    const change = parseFloat(data.P);
    const changeElement = document.getElementById('priceChange');
    changeElement.textContent = (change >= 0 ? '+' : '') + change.toFixed(2) + '%';
    changeElement.style.color = change >= 0 ? '#00ff88' : '#ff0055';
    
    const volume = parseFloat(data.q);
    document.getElementById('volume').textContent = '$' + (volume / 1000000).toFixed(2) + 'M';
}

// Update order book
function updateOrderBook(data) {
    if (data.bids && data.asks) {
        orderbookData.bids = data.bids.slice(0, 10);
        orderbookData.asks = data.asks.slice(0, 10);
        
        renderOrderBook();
        
        // Calculate spread
        if (data.bids[0] && data.asks[0]) {
            const spread = parseFloat(data.asks[0][0]) - parseFloat(data.bids[0][0]);
            document.getElementById('spread').textContent = '$' + spread.toFixed(2);
            document.getElementById('orderbookSpread').textContent = '$' + spread.toFixed(2);
        }
    }
}

// Render order book
function renderOrderBook() {
    const asksContainer = document.getElementById('orderbookAsks');
    const bidsContainer = document.getElementById('orderbookBids');
    
    asksContainer.innerHTML = '';
    bidsContainer.innerHTML = '';
    
    // Render asks (reverse order for visual effect)
    const reversedAsks = [...orderbookData.asks].reverse();
    reversedAsks.forEach(ask => {
        const row = createOrderBookRow(ask, 'ask');
        asksContainer.appendChild(row);
    });
    
    // Render bids
    orderbookData.bids.forEach(bid => {
        const row = createOrderBookRow(bid, 'bid');
        bidsContainer.appendChild(row);
    });
}

function createOrderBookRow([price, amount], side) {
    const row = document.createElement('div');
    row.className = `orderbook-row ${side}`;
    
    const total = parseFloat(price) * parseFloat(amount);
    const maxTotal = Math.max(...orderbookData.bids.map(b => parseFloat(b[0]) * parseFloat(b[1])),
                              ...orderbookData.asks.map(a => parseFloat(a[0]) * parseFloat(a[1])));
    const percentage = (total / maxTotal) * 100;
    
    row.innerHTML = `
        <div class="orderbook-bg" style="width: ${percentage}%"></div>
        <span>${parseFloat(price).toFixed(2)}</span>
        <span>${parseFloat(amount).toFixed(4)}</span>
        <span>${total.toFixed(2)}</span>
    `;
    
    return row;
}

// Update trades
function updateTrades(data) {
    const trade = {
        time: new Date(data.T),
        price: parseFloat(data.p),
        amount: parseFloat(data.q),
        side: data.m ? 'sell' : 'buy',
        total: parseFloat(data.p) * parseFloat(data.q)
    };
    
    tradesData.unshift(trade);
    if (tradesData.length > 50) {
        tradesData.pop();
    }
    
    // Update volume stats
    if (trade.side === 'buy') {
        buyVolume += trade.amount;
    } else {
        sellVolume += trade.amount;
    }
    
    renderTrades();
    updateVolumeStats();
}

// Render trades
function renderTrades() {
    const container = document.getElementById('tradesBody');
    container.innerHTML = '';
    
    tradesData.slice(0, 20).forEach(trade => {
        const row = document.createElement('div');
        row.className = `trade-row ${trade.side}`;
        row.innerHTML = `
            <span class="trade-time">${trade.time.toLocaleTimeString()}</span>
            <span>${trade.price.toFixed(2)}</span>
            <span>${trade.amount.toFixed(4)}</span>
            <span class="trade-side">${trade.side.toUpperCase()}</span>
            <span>${trade.total.toFixed(2)}</span>
        `;
        container.appendChild(row);
    });
}

// Update volume statistics
function updateVolumeStats() {
    document.getElementById('buyVolume').textContent = buyVolume.toFixed(4);
    document.getElementById('sellVolume').textContent = sellVolume.toFixed(4);
    document.getElementById('tradeDelta').textContent = (buyVolume - sellVolume).toFixed(4);
    
    document.getElementById('tradeDelta').style.color = 
        (buyVolume - sellVolume) >= 0 ? '#00ff88' : '#ff0055';
}

// Generate mock cumulative delta
function generateCumulativeDelta(count) {
    const data = [];
    let cumulative = 0;
    for (let i = 0; i < count; i++) {
        cumulative += (Math.random() - 0.5) * 100;
        data.push(cumulative);
    }
    return data;
}

// Generate mock volume data
function generateVolumeData(count) {
    const buyVol = [];
    const sellVol = [];
    for (let i = 0; i < count; i++) {
        buyVol.push(Math.random() * 50 + 10);
        sellVol.push(Math.random() * 50 + 10);
    }
    return { buyVol, sellVol };
}

// Update all market prices
async function updatePrices() {
    try {
        const response = await fetch('https://api.binance.com/api/v3/ticker/24hr');
        const tickers = await response.json();
        
        document.querySelectorAll('.market-item').forEach(item => {
            const symbol = item.dataset.symbol;
            const ticker = tickers.find(t => t.symbol === symbol);
            
            if (ticker) {
                const price = parseFloat(ticker.lastPrice);
                const change = parseFloat(ticker.priceChangePercent);
                
                const priceEl = item.querySelector('.price');
                const changeEl = item.querySelector('.change');
                
                priceEl.textContent = '$' + (price >= 1 ? 
                    price.toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2}) :
                    price.toFixed(4)
                );
                
                changeEl.textContent = (change >= 0 ? '+' : '') + change.toFixed(2) + '%';
                changeEl.className = 'change ' + (change >= 0 ? 'positive' : 'negative');
            }
        });
    } catch (error) {
        console.error('Error updating prices:', error);
    }
}

// Setup event listeners
function setupEventListeners() {
    // Market selection
    document.querySelectorAll('.market-item').forEach(item => {
        item.addEventListener('click', () => {
            document.querySelectorAll('.market-item').forEach(i => i.classList.remove('active'));
            item.classList.add('active');
            currentSymbol = item.dataset.symbol;
            
            const symbolText = item.querySelector('.market-symbol').textContent;
            document.querySelector('.market-title').textContent = symbolText;
            
            // Reset volume
            buyVolume = 0;
            sellVolume = 0;
            tradesData = [];
            
            // Reconnect WebSocket
            connectWebSocket();
            fetchInitialData();
        });
    });
    
    // Timeframe selection
    document.querySelectorAll('.timeframe-btn').forEach(btn => {
        btn.addEventListener('click', () => {
            document.querySelectorAll('.timeframe-btn').forEach(b => b.classList.remove('active'));
            btn.classList.add('active');
            currentTimeframe = btn.dataset.timeframe;
            fetchInitialData();
        });
    });
}
