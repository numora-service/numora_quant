console.log("Chart JS berhasil dipanggil")

function TEST(){
    return console.log("HAIIII")
}



window.renderNumoraChart = function(data) {
    const canvas = document.getElementById('CANVAS');
    
    if (!canvas) {
        console.error("Canvas tidak ditemukan!");
        return;
    }
    
    const ctx = canvas.getContext('2d');

    // Contoh Data OHLC
    const data = [
        { open: 100, high: 120, low: 90, close: 110 },
        { open: 110, high: 130, low: 105, close: 125 }
    ];

    function draw() {
        ctx.clearRect(0, 0, canvas.width, canvas.height); // Hapus layar sebelum gambar ulang
        
        data.forEach((d, i) => {
            const x = i * 50 + 20; // Posisi horizontal
            const candleWidth = 30;

            // Logika Warna
            ctx.strokeStyle = d.close >= d.open ? '#26a69a' : '#ef5350';
            ctx.fillStyle = d.close >= d.open ? '#26a69a' : '#ef5350';

            // 1. Gambar Wick (Garis High-Low)
            ctx.beginPath();
            ctx.moveTo(x + candleWidth/2, d.high);
            ctx.lineTo(x + candleWidth/2, d.low);
            ctx.stroke();

            // 2. Gambar Body (Kotak Open-Close)
            const bodyHeight = Math.abs(d.open - d.close);
            ctx.fillRect(x, Math.min(d.open, d.close), candleWidth, bodyHeight);
        });

        const displayData = hoveredCandle || data[data.length - 1]; 

        if (displayData) {
            // Gambar Ticker (HYPE)
            ctx.font = "bold 14px Arial";
            ctx.fillStyle = "#00FFFF"; // Cyan
            ctx.fillText("HYPE", 15, 25);

            // Gambar Angka OHLC
            ctx.font = "12px Arial";
            ctx.fillStyle = "#A3A3A3"; // Abu-abu
            const text = `O: ${displayData.open}   H: ${displayData.high}   L: ${displayData.low}   C: ${displayData.close}`;
            ctx.fillText(text, 65, 25); // Posisi digeser ke kanan setelah Ticker
        }

        canvas.addEventListener('mousemove', (event) => {
            // Dapatkan koordinat mouse relatif terhadap kanvas
            const rect = canvas.getBoundingClientRect();
            const mouseX = event.clientX - rect.left;

            // Hitung Index Candle: (mouseX - offset_awal) / jarak_antar_candle
            // Karena x = i * 50 + 20, maka rumusnya dibalik:
            const index = Math.round((mouseX - 20 - (30/2)) / 50);

            // Jika kursor tepat berada di atas salah satu index data
            if (index >= 0 && index < data.length) {
                hoveredCandle = data[index];
            } else {
                hoveredCandle = null;
            }
                draw(); // Gambar ulang layar secara instan (0 latensi!)
        });

        // Kembalikan ke candle terakhir jika mouse keluar layar
        canvas.addEventListener('mouseleave', () => {
            hoveredCandle = null;
            draw();
        });
    }

    draw();
};