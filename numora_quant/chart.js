console.log("Chart JS berhasil dipanggil")

function TEST(){
    return console.log("HAIIII")
}

// window.TEST = function () { console.log("HAIIII") }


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
    }

    draw();
};