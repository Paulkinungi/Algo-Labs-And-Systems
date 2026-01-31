// Animate statistics counters
function animateCounter(element) {
    const target = parseFloat(element.dataset.target);
    const suffix = element.textContent.includes('%') ? '%' : '+';
    const duration = 2000;
    const start = 0;
    const startTime = performance.now();

    function update(currentTime) {
        const elapsed = currentTime - startTime;
        const progress = Math.min(elapsed / duration, 1);
        
        const easeOutQuart = 1 - Math.pow(1 - progress, 4);
        const current = start + (target - start) * easeOutQuart;
        
        if (suffix === '%') {
            element.textContent = current.toFixed(2) + '%';
        } else {
            element.textContent = Math.floor(current) + suffix;
        }
        
        if (progress < 1) {
            requestAnimationFrame(update);
        }
    }
    
    requestAnimationFrame(update);
}

// Initialize counters on load
document.addEventListener('DOMContentLoaded', () => {
    setTimeout(() => {
        document.querySelectorAll('.stat-value').forEach(animateCounter);
    }, 500);
});

// Hero Chart
const ctx = document.getElementById('heroChart');
if (ctx) {
    const chart = new Chart(ctx, {
        type: 'line',
        data: {
            labels: Array.from({length: 50}, (_, i) => ''),
            datasets: [{
                label: 'Price',
                data: generateMockData(50, 80000, 2000),
                borderColor: '#00ff88',
                backgroundColor: 'rgba(0, 255, 136, 0.1)',
                borderWidth: 2,
                fill: true,
                tension: 0.4,
                pointRadius: 0
            }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { display: false },
                tooltip: { enabled: false }
            },
            scales: {
                x: { display: false },
                y: { 
                    display: true,
                    grid: {
                        color: 'rgba(26, 31, 46, 0.5)',
                        drawBorder: false
                    },
                    ticks: {
                        color: '#8b92a0',
                        font: {
                            family: 'JetBrains Mono',
                            size: 10
                        },
                        callback: function(value) {
                            return '$' + (value/1000).toFixed(0) + 'k';
                        }
                    }
                }
            },
            animation: {
                duration: 2000,
                easing: 'easeInOutQuart'
            }
        }
    });

    // Animate chart
    setInterval(() => {
        chart.data.datasets[0].data.shift();
        chart.data.datasets[0].data.push(
            chart.data.datasets[0].data[chart.data.datasets[0].data.length - 1] + 
            (Math.random() - 0.5) * 500
        );
        chart.update('none');
    }, 2000);
}

function generateMockData(count, base, variance) {
    const data = [];
    let current = base;
    for (let i = 0; i < count; i++) {
        current += (Math.random() - 0.5) * variance;
        data.push(current);
    }
    return data;
}

// Fetch live prices from Binance
async function updateLivePrices() {
    const symbols = ['BTCUSDT', 'ETHUSDT', 'SOLUSDT', 'BNBUSDT', 'XRPUSDT', 'ADAUSDT', 'DOGEUSDT', 'AVAXUSDT'];
    
    try {
        const response = await fetch('https://api.binance.com/api/v3/ticker/24hr');
        const tickers = await response.json();
        
        symbols.forEach(symbol => {
            const ticker = tickers.find(t => t.symbol === symbol);
            if (ticker) {
                const priceElement = document.querySelector(`[data-symbol="${symbol}"]`);
                const changeElement = priceElement?.nextElementSibling;
                
                if (priceElement) {
                    const price = parseFloat(ticker.lastPrice);
                    priceElement.textContent = '$' + (price >= 1 ? 
                        price.toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 2}) :
                        price.toFixed(4)
                    );
                }
                
                if (changeElement) {
                    const change = parseFloat(ticker.priceChangePercent);
                    changeElement.textContent = (change >= 0 ? '+' : '') + change.toFixed(2) + '%';
                    changeElement.className = 'asset-change ' + (change >= 0 ? 'positive' : 'negative');
                }
            }
        });
    } catch (error) {
        console.error('Error fetching prices:', error);
    }
}

// Update prices on load and every 10 seconds
if (document.querySelector('.assets')) {
    updateLivePrices();
    setInterval(updateLivePrices, 10000);
}

// Scroll animations
const observerOptions = {
    threshold: 0.1,
    rootMargin: '0px 0px -100px 0px'
};

const observer = new IntersectionObserver((entries) => {
    entries.forEach(entry => {
        if (entry.isIntersecting) {
            entry.target.classList.add('animate-in');
            observer.unobserve(entry.target);
        }
    });
}, observerOptions);

document.querySelectorAll('.feature-card, .asset-card').forEach(el => {
    observer.observe(el);
});
