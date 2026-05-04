import pandas as pd
import plotly.graph_objects as go




def scale_sizes(series, min_px=12, max_px=35):
    """Mengubah nilai Delta mentah menjadi ukuran piksel (10px - 35px)""" 
    s_min = series.min()
    s_max = series.max()
    # Cegah error jika semua nilai sama (pembagian dengan nol)
    if s_max > s_min:
        return min_px + (series - s_min) / (s_max - s_min) * (max_px - min_px)
    return pd.Series([min_px] * len(series), index=series.index)



# AGRESSION
def numora_aggression_function(df: pd.DataFrame) ->pd.DataFrame:
    
    # Hitung Taker Sell (Total Vol - Taker Buy Vol)
    df['taker_sell_vol']    = df['volume'] - df['taker_buy_base_asset_volume']
    # Hitung Net Delta (Beli - Jual)
    df['delta']             = df['taker_buy_base_asset_volume'] - df['taker_sell_vol']
    # Cari rata-rata dan deviasi standar untuk mencari Anomali/Spike
    d_std                   = df['delta'].std()
    d_mean                  = df['delta'].mean()
    
    
    # Ambil HANYA baris-baris 1 menit yang memicu agresi ekstrim
    buy_spikes  = df[df['delta'] > (d_mean + 3 * d_std)]
    sell_spikes = df[df['delta'] < (d_mean - 3 * d_std)]
    
    
    buy_sizes   = scale_sizes(buy_spikes['delta'])
    sell_sizes  = scale_sizes(buy_spikes['delta'].abs())
    
    return buy_spikes, sell_spikes, buy_sizes, sell_sizes


def aggression_Figure(fig:go.Figure, df: pd.DataFrame) ->pd.DataFrame:
    
    buy_spikes, sell_spikes, buy_sizes, sell_sizes = numora_aggression_function(df)
    
    
    # Trace 2: Aggressive Buy 
    # --- TRACE TAMBAHAN: Aggressive Buy ---
    if not buy_spikes.empty:
        fig.add_trace(go.Scatter(
            x=buy_spikes['datetime'],
            y=buy_spikes['low'] * 0.9995, # Kasih jarak sedikit di bawah harga Low 1m tersebut
            mode='markers',
            name='Aggressive Buy',
            marker=dict(symbol='circle', size=buy_sizes, color='rgba(150, 237, 137, 0.2)', line=dict(width=1, color='rgba(150, 237, 137, 1)')),
            hovertext=buy_spikes['delta'].apply(lambda x: f"Net Buy: {x:,.2f}"),
            # hoverinfo="text+x",
            hoverinfo="none",
            showlegend=False,
            # xaxis="x2",
        ))

    # --- TRACE TAMBAHAN: Aggressive Sell ---
    if not sell_spikes.empty:
        fig.add_trace(go.Scatter(
            x=sell_spikes['datetime'],
            y=sell_spikes['high'] * 1.0005, # Kasih jarak sedikit di atas harga High 1m tersebut
            mode='markers',
            name='Aggressive Sell',
            marker=dict(symbol='circle', size=sell_sizes, color='rgba(255, 56, 242, 0.2)', line=dict(width=1, color='rgba(255, 56, 242, 1)')),
            hovertext=sell_spikes['delta'].apply(lambda x: f"Net Sell: {abs(x):,.2f}"),
            # hoverinfo="text+x",
            hoverinfo="none",
            showlegend=False,
            # xaxis="x2",
        )) 
    
    return fig