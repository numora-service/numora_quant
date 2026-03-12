console.log("Chart JS berhasil dipanggil")


// assets/chart.js

// const state = {
//     data: [],
//     layout: { yAxisWidth: 65, xAxisHeight: 30 },
//     timeScale: { barSpacing: 12, rightOffset: 100 },
//     priceScale: { min: 0, max: 0, range: 0 },
//     mouse: { x: 0, y: 0, isDragging: false, lastX: 0, lastY: 0, isHover: false }
// };

// window.renderNumoraChart = function(rawData) {
//     // --- 1. PROTEKSI DATA KETAT (ANTI-CRASH) ---
//     if (!rawData) return;
    
//     // Jika masih berupa string, coba terjemahkan
//     let parsedData = rawData;
//     if (typeof rawData === 'string') {
//         try {
//             // Mengubah kutip tunggal python ke kutip ganda JSON
//             let validJsonStr = rawData.replace(/'/g, '"');
//             parsedData = JSON.parse(validJsonStr);
//         } catch (e) {
//             console.warn("Bukan JSON valid, format string ditolak.");
//             return;
//         }
//     }

//     if (!Array.isArray(parsedData)) return;

//     // Saring dan buang semua elemen yang null/undefined/rusak!
//     state.data = parsedData.filter(d => d !== null && d !== undefined);

//     // Jika array ternyata kosong setelah disaring, HENTIKAN proses gambar.
//     if (state.data.length === 0) {
//         console.warn("Data valid kosong. Menunggu data baru...");
//         return;
//     }

//     // --- 2. PERSIAPAN KANVAS ---
//     const canvas = document.getElementById('CANVAS');
//     if (!canvas) return;
//     const ctx = canvas.getContext('2d');

//     const chartWidth = canvas.width - state.layout.yAxisWidth;
//     const chartHeight = canvas.height - state.layout.xAxisHeight;

//     const getC = (i) => {
//         const d = state.data[i];
//         if (!d) return null;
//         return {
//             o: parseFloat(d.o ?? d.O ?? d.open ?? 0),
//             h: parseFloat(d.h ?? d.H ?? d.high ?? 0),
//             l: parseFloat(d.l ?? d.L ?? d.low ?? 0),
//             c: parseFloat(d.c ?? d.C ?? d.close ?? 0),
//             time: d.Time || d.time || d.T || d.t || null
//         };
//     };

//     // --- 3. AUTO-SCALE HARGA (SUDAH DIPERBAIKI) ---
//     const updatePriceScale = () => {
//         if (state.data.length === 0) return;
        
//         let visMin = Infinity; let visMax = -Infinity;
//         let hasVisible = false;
        
//         for (let i = 0; i < state.data.length; i++) {
//             const x = indexToCoordinate(i);
//             if (x > -50 && x < chartWidth + 50) {
//                 const d = getC(i);
//                 if (d) {
//                     if (d.h > visMax) visMax = d.h;
//                     if (d.l < visMin) visMin = d.l;
//                     hasVisible = true;
//                 }
//             }
//         }
        
//         // Perbaikan Line 56: Mencegah error "reading 'l'"
//         if (!hasVisible || visMin === Infinity) { 
//             const d0 = getC(0);
//             if (d0) {
//                 visMin = d0.l; 
//                 visMax = d0.h; 
//             } else {
//                 // Fallback darurat jika getC(0) gagal
//                 visMin = 0; visMax = 100; 
//             }
//         }
        
//         const padding = Math.max((visMax - visMin) * 0.1, 1); 
//         state.priceScale.min = visMin - padding;
//         state.priceScale.max = visMax + padding;
//         state.priceScale.range = state.priceScale.max - state.priceScale.min;
//     };

//     const indexToCoordinate = (index) => {
//         const lastIndex = state.data.length - 1;
//         return chartWidth - state.timeScale.rightOffset - ((lastIndex - index) * state.timeScale.barSpacing);
//     };

//     const coordinateToIndex = (x) => {
//         const lastIndex = state.data.length - 1;
//         const distFromRight = chartWidth - state.timeScale.rightOffset - x;
//         return Math.round(lastIndex - (distFromRight / state.timeScale.barSpacing));
//     };

//     const priceToCoordinate = (price) => chartHeight - (((price - state.priceScale.min) / state.priceScale.range) * chartHeight);
//     const coordinateToPrice = (y) => state.priceScale.min + (((chartHeight - y) / chartHeight) * state.priceScale.range);

//     // --- 4. EVENT LISTENERS ---
//     if (!canvas.dataset.hasListeners) {
//         canvas.addEventListener('mousedown', (e) => {
//             state.mouse.isDragging = true;
//             state.mouse.lastX = e.offsetX;
//             canvas.style.cursor = 'grabbing';
//         });

//         canvas.addEventListener('mousemove', (e) => {
//             state.mouse.x = e.offsetX; state.mouse.y = e.offsetY;
//             state.mouse.isHover = true;
//             if (state.mouse.isDragging) {
//                 state.timeScale.rightOffset -= (e.offsetX - state.mouse.lastX); 
//                 state.mouse.lastX = e.offsetX;
//             }
//             requestAnimationFrame(draw);
//         });

//         canvas.addEventListener('mouseup', () => { state.mouse.isDragging = false; canvas.style.cursor = 'crosshair'; });
//         canvas.addEventListener('mouseleave', () => { state.mouse.isHover = false; state.mouse.isDragging = false; requestAnimationFrame(draw); });

//         canvas.addEventListener('wheel', (e) => {
//             e.preventDefault();
//             const zoomFactor = e.deltaY < 0 ? 1.05 : 0.95;
//             const mouseIdx = coordinateToIndex(state.mouse.x);
//             state.timeScale.barSpacing = Math.max(2, Math.min(state.timeScale.barSpacing * zoomFactor, 100));
            
//             // Pertahankan posisi mouse sebagai pusat zoom
//             const newMouseX = indexToCoordinate(mouseIdx);
//             state.timeScale.rightOffset += (state.mouse.x - newMouseX);
            
//             requestAnimationFrame(draw);
//         }, { passive: false });

//         canvas.dataset.hasListeners = "true";
//         canvas.style.cursor = 'crosshair';
//     }

//     // --- 5. RENDER ENGINE ---
//     function draw() {
//         if (state.data.length === 0) return; // Keamanan ekstra

//         ctx.fillStyle = '#131722'; 
//         ctx.fillRect(0, 0, canvas.width, canvas.height);

//         updatePriceScale(); 

//         ctx.save();
//         ctx.beginPath(); ctx.rect(0, 0, chartWidth, chartHeight); ctx.clip();

//         // Grid Horizontal
//         ctx.strokeStyle = '#1e222d'; ctx.lineWidth = 1;
//         for(let i=1; i<8; i++) {
//             const y = (chartHeight / 8) * i;
//             ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(chartWidth, y); ctx.stroke();
//         }

//         // Gambar Candle
//         for (let i = 0; i < state.data.length; i++) {
//             const x = indexToCoordinate(i);
//             if (x < -state.timeScale.barSpacing || x > chartWidth + state.timeScale.barSpacing) continue;

//             const d = getC(i);
//             if (!d) continue; // Keamanan ekstra jika elemen rusak di tengah array

//             const yOpen = priceToCoordinate(d.o);
//             const yClose = priceToCoordinate(d.c);
//             const yHigh = priceToCoordinate(d.h);
//             const yLow = priceToCoordinate(d.l);

//             const isBull = d.c >= d.o;
//             const color = isBull ? '#089981' : '#f23645';
//             const bodyWidth = Math.max(1, state.timeScale.barSpacing * 0.7);

//             // Wick
//             ctx.strokeStyle = color; ctx.lineWidth = Math.max(1, bodyWidth * 0.1);
//             ctx.beginPath(); ctx.moveTo(x, yHigh); ctx.lineTo(x, yLow); ctx.stroke();

//             // Body
//             ctx.fillStyle = color;
//             ctx.fillRect(x - bodyWidth/2, Math.min(yOpen, yClose), bodyWidth, Math.max(1, Math.abs(yOpen - yClose)));
//         }

//         // Garis Harga Terakhir
//         const lastD = getC(state.data.length - 1);
//         if (lastD) {
//             const lastY = priceToCoordinate(lastD.c);
//             ctx.strokeStyle = lastD.c >= lastD.o ? '#089981' : '#f23645';
//             ctx.setLineDash([3, 3]); ctx.beginPath(); ctx.moveTo(0, lastY); ctx.lineTo(chartWidth, lastY); ctx.stroke(); ctx.setLineDash([]);
//         }

//         ctx.restore();

//         // Sumbu Harga (Y)
//         ctx.fillStyle = '#131722'; ctx.fillRect(chartWidth, 0, state.layout.yAxisWidth, canvas.height);
//         ctx.strokeStyle = '#2a2e39'; ctx.beginPath(); ctx.moveTo(chartWidth, 0); ctx.lineTo(chartWidth, chartHeight); ctx.stroke();
        
//         ctx.fillStyle = '#b2b5be'; ctx.font = '12px Arial'; ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
//         for(let i=1; i<8; i++) {
//             const y = (chartHeight / 8) * i;
//             ctx.fillText(coordinateToPrice(y).toFixed(2), chartWidth + 5, y);
//         }

//         // Sumbu Waktu (X)
//         ctx.fillStyle = '#131722'; ctx.fillRect(0, chartHeight, canvas.width, state.layout.xAxisHeight);
//         ctx.strokeStyle = '#2a2e39'; ctx.beginPath(); ctx.moveTo(0, chartHeight); ctx.lineTo(canvas.width, chartHeight); ctx.stroke();
        
//         ctx.fillStyle = '#b2b5be'; ctx.font = '11px Arial'; ctx.textAlign = 'center'; ctx.textBaseline = 'top';
//         const step = Math.max(1, Math.ceil(80 / state.timeScale.barSpacing));
//         for (let i = 0; i < state.data.length; i+=step) {
//             const x = indexToCoordinate(i);
//             if (x > 0 && x < chartWidth) {
//                 const d = getC(i);
//                 if(!d) continue;
//                 let tText = `Idx ${i}`;
//                 if(d.time) { const date = new Date(d.time); tText = `${date.getHours()}:${String(date.getMinutes()).padStart(2,'0')}`; }
//                 ctx.fillText(tText, x, chartHeight + 8);
//                 ctx.beginPath(); ctx.moveTo(x, chartHeight); ctx.lineTo(x, chartHeight + 5); ctx.stroke();
//             }
//         }

//         // Crosshair & Tooltip
//         if (state.mouse.isHover && state.mouse.x < chartWidth && state.mouse.y < chartHeight) {
//             ctx.strokeStyle = '#787b86'; ctx.setLineDash([4, 4]);
//             ctx.beginPath(); ctx.moveTo(state.mouse.x, 0); ctx.lineTo(state.mouse.x, chartHeight); ctx.stroke();
//             ctx.beginPath(); ctx.moveTo(0, state.mouse.y); ctx.lineTo(chartWidth, state.mouse.y); ctx.stroke();
//             ctx.setLineDash([]);

//             ctx.fillStyle = '#2a2e39'; ctx.fillRect(chartWidth, state.mouse.y - 12, state.layout.yAxisWidth, 24);
//             ctx.fillStyle = 'white'; ctx.textAlign = 'left'; ctx.textBaseline = 'middle';
//             ctx.fillText(coordinateToPrice(state.mouse.y).toFixed(2), chartWidth + 5, state.mouse.y);

//             const hIdx = coordinateToIndex(state.mouse.x);
//             let hText = `Idx ${hIdx}`;
//             if(state.data[hIdx]) {
//                 const hd = getC(hIdx);
//                 if(hd && hd.time) { const dObj = new Date(hd.time); hText = `${dObj.getHours()}:${String(dObj.getMinutes()).padStart(2,'0')}`; }
//             }
//             ctx.fillStyle = '#2a2e39'; const tw = ctx.measureText(hText).width + 20;
//             ctx.fillRect(state.mouse.x - tw/2, chartHeight, tw, 24);
//             ctx.fillStyle = 'white'; ctx.textAlign = 'center'; ctx.textBaseline = 'top';
//             ctx.fillText(hText, state.mouse.x, chartHeight + 6);
//         }
//     }

//     requestAnimationFrame(draw); 
// };


// diatas bagus taapi belum rapi

// assets/chart.js

let tvChart = null;
let candleSeries = null;
let dailyOpenLine = null; // Variabel baru untuk menampung garis Daily Open

window.renderNumoraChart = function(rawData) {
    if (!rawData || rawData.length === 0) return;
    
    // 1. Format Data (MENGAMBIL VOLUME JUGA)
    let data = rawData;
    if (typeof rawData === 'string') {
        try { data = JSON.parse(rawData.replace(/'/g, '"')); } catch (e) { return; }
    }
    
    const formattedData = data.map((d, i) => {
        let unixTime = d.Time || d.time ? new Date(d.Time || d.time).getTime() / 1000 : Math.floor(Date.now() / 1000) - ((data.length - i) * 60);
        return {
            time: unixTime,
            open: parseFloat(d.o ?? d.O ?? d.open ?? 0),
            high: parseFloat(d.h ?? d.H ?? d.high ?? 0),
            low: parseFloat(d.l ?? d.L ?? d.low ?? 0),
            close: parseFloat(d.c ?? d.C ?? d.close ?? 0),
            volume: parseFloat(d.v ?? d.V ?? d.volume ?? 0) // 👈 TAMBAHAN: Ekstrak data volume
        };
    }).sort((a, b) => a.time - b.time);

    const uniqueData = [];
    formattedData.forEach(d => {
        if (uniqueData.length === 0 || uniqueData[uniqueData.length - 1].time !== d.time) uniqueData.push(d);
    });

    const container = document.getElementById('chart-container');
    if (!container) return;

    // PASTIKAN CONTAINER RELATIVE AGAR TEKS TIDAK KELUAR BATAS
    container.style.position = 'relative';

    // 2. Bangun Chart & Elemen Legend
    if (!tvChart) { // Asumsi tvChart & candleSeries adalah variabel global di file JS-mu
        tvChart = LightweightCharts.createChart(container, {
            autoSize: true,  
            handleScale: {
                axisDoubleClickReset: false, 
            },
            layout: { background: { type: 'solid', color: '#131722' }, textColor: '#d1d4dc' },
            grid: { vertLines: { color: '#2b2b43' }, horzLines: { color: '#2b2b43' } },
            crosshair: { mode: LightweightCharts.CrosshairMode.Normal },
            rightPriceScale: { borderColor: '#2b2b43' },
            timeScale: { borderColor: '#2b2b43', timeVisible: true },
        });

        candleSeries = tvChart.addSeries(LightweightCharts.CandlestickSeries, {
            upColor: '#089981', downColor: '#f23645', borderVisible: false,
            wickUpColor: '#089981', wickDownColor: '#f23645',
        });

        // --- 👇 TAMBAHAN: BUAT ELEMEN LEGEND OHLCV 👇 ---
        const legend = document.createElement('div');
        legend.id = 'numora-legend';
        legend.style = `
            position: absolute;
            left: 12px;
            top: 12px;
            z-index: 10;
            font-family: -apple-system, BlinkMacSystemFont, sans-serif;
            font-size: 13px;
            line-height: 1.5;
            color: #d1d4dc;
            pointer-events: none; /* Penting: agar kursor mouse tidak terhalang teks */
        `;
        container.appendChild(legend);

        // Fungsi Helper untuk Update Teks
        const setTooltipHtml = (d) => {
            if (!d) return;
            const color = d.close >= d.open ? '#089981' : '#f23645'; // Warna hijau/merah
            legend.innerHTML = `
                <div style="font-size: 16px; font-weight: bold; margin-bottom: 2px; color: #00FFFF;">HYPE</div>
                <div>
                    O <span style="color: ${color}">${d.open.toFixed(4)}</span> &nbsp;
                    H <span style="color: ${color}">${d.high.toFixed(4)}</span> &nbsp;
                    L <span style="color: ${color}">${d.low.toFixed(4)}</span> &nbsp;
                    C <span style="color: ${color}">${d.close.toFixed(4)}</span> &nbsp;
                    Vol <span style="color: #F5A623">${d.volume ? d.volume.toFixed(2) : '0.00'}</span>
                </div>
            `;
        };

        // Event Listener saat Mouse Geser
        tvChart.subscribeCrosshairMove((param) => {
            // Jika kursor keluar dari chart, tampilkan candle paling terakhir
            if (param.point === undefined || !param.time || param.point.x < 0 || param.point.x > container.clientWidth || param.point.y < 0 || param.point.y > container.clientHeight) {
                setTooltipHtml(uniqueData[uniqueData.length - 1]);
            } else {
                // Trik Quant: Lightweight API kadang membuang 'volume', jadi kita cari data utuhnya dari array uniqueData berdasarkan waktu (param.time)
                const hoverData = uniqueData.find(item => item.time === param.time);
                if (hoverData) setTooltipHtml(hoverData);
            }
        });
    }

    // 3. Masukkan data
    candleSeries.setData(uniqueData);
    tvChart.timeScale().fitContent();

    // Trigger update legend pertama kali setelah data masuk (tampilkan candle terakhir)
    const legendEl = document.getElementById('numora-legend');
    if (legendEl && uniqueData.length > 0) {
        const lastCandle = uniqueData[uniqueData.length - 1];
        const color = lastCandle.close >= lastCandle.open ? '#089981' : '#f23645';
        legendEl.innerHTML = `
            <div style="font-size: 16px; font-weight: bold; margin-bottom: 2px; color: #00FFFF;">HYPE</div>
            <div>
                O <span style="color: ${color}">${lastCandle.open.toFixed(4)}</span> &nbsp;
                H <span style="color: ${color}">${lastCandle.high.toFixed(4)}</span> &nbsp;
                L <span style="color: ${color}">${lastCandle.low.toFixed(4)}</span> &nbsp;
                C <span style="color: ${color}">${lastCandle.close.toFixed(4)}</span> &nbsp;
                Vol <span style="color: #F5A623">${lastCandle.volume ? lastCandle.volume.toFixed(2) : '0.00'}</span>
            </div>
        `;
    }

    // --- 4. LOGIKA GARIS DAILY OPEN (TIDAK ADA YANG DIUBAH) ---
    const lastCandle = uniqueData[uniqueData.length - 1];
    const lastDate = new Date(lastCandle.time * 1000);
    const targetYear = lastDate.getUTCFullYear();
    const targetMonth = lastDate.getUTCMonth();
    const targetDate = lastDate.getUTCDate();

    let dailyOpenPrice = lastCandle.open; 
    for (let i = 0; i < uniqueData.length; i++) {
        const d = new Date(uniqueData[i].time * 1000);
        if (d.getUTCFullYear() === targetYear && d.getUTCMonth() === targetMonth && d.getUTCDate() === targetDate) {
            dailyOpenPrice = uniqueData[i].open;
            break; 
        }
    }

    if (typeof dailyOpenLine !== 'undefined' && dailyOpenLine) {
        candleSeries.removePriceLine(dailyOpenLine);
    }

    // Asumsi dailyOpenLine adalah global
    window.dailyOpenLine = candleSeries.createPriceLine({
        price: dailyOpenPrice,
        color: '#F5A623', 
        lineWidth: 2,
        lineStyle: LightweightCharts.LineStyle.Dashed,
        axisLabelVisible: true,
        title: 'D.Open', 
    });
};