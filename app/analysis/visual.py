import pandas as pd
import plotly.graph_objects as go




    

def plot_snapshot_save_to_html(data, symbol: str = "HYPE"):
    
    # 1. KONVERSI LIST MENJADI DATAFRAME DI SINI
    kl = pd.DataFrame(data)
    
    # 2. Pastikan kolom harga dan volume berupa angka (float)
    cols_to_float = ['O', 'H', 'L', 'C', 'Vol']
    for col in cols_to_float:
        kl[col] = kl[col].astype(float)
        
    # 3. Bangun grafik Candlestick
    fig = go.Figure(data=[go.Candlestick(
        x=kl['Time'], # Atau 'ISOtime' jika kamu pakai kolom itu
        open=kl['O'],
        high=kl['H'],
        low=kl['L'],
        close=kl['C'],
        name=symbol
    )])
    
    # ... (sisa kode layout dan save_html sama seperti sebelumnya) ...
    
    # Simpan sebagai file HTML mandiri
    nama_file = f"chart_{symbol}.html"
    fig.write_html(nama_file)
    print(f"✅ File interaktif berhasil disimpan: {nama_file}")
    
    
def get_snapshot_convert_to_html(data, symbol: str = "HYPE"):
    # 1. Konversi ke DataFrame
    kl = pd.DataFrame(data)
     
    if not kl.empty:
        daily_open_price = float(kl.iloc[0]['O'])
    else:
        daily_open_price = 0
    
    # 2. Pastikan tipe data angka
    cols_to_float = ['O', 'H', 'L', 'C', 'Vol']
    for col in cols_to_float:
        kl[col] = kl[col].astype(float)
        
    # 3. Bangun grafik Candlestick
    # Pastikan x menggunakan 'ISOtime' atau 'Time' sesuai kolom yang ada di kodemu
    fig = go.Figure(data=[go.Candlestick(
        x=kl['ISOtime'], 
        open=kl['O'],
        high=kl['H'],
        low=kl['L'],
        close=kl['C'],
        name=symbol
    )])
     
    fig.add_hline(
        y=daily_open_price, 
        line_dash="dash",          # Garis putus-putus
        line_color="silver",        # Warna cerah agar terlihat
        line_width=1,
        annotation_text="open", # Label teks di samping garis
        annotation_position="top right"
    )
    
    fig.update_layout(
        title=f'{symbol}',
        yaxis_title='Harga (USD)',
        xaxis_title='Waktu (UTC+08)',
        xaxis_rangeslider_visible=False,
        template='plotly_dark'
    )
    
    # 4. KEMBALIKAN SEBAGAI STRING HTML (Jangan di-save)
    # include_plotlyjs='cdn' membuat file super ringan karena memuat library dari internet
    html_string = fig.to_html(full_html=True, include_plotlyjs='cdn')
    
    return html_string