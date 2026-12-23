import pandas as pd
from numora_quant._quant_core_calculation._1_data_n_research.features._tpo_compute import segment_block_minutes
from numora_quant._quant_core_visual._1_data_n_research.figures.tpo_figures import Merge_Segments


def test_segment_block_minutes():
    assert segment_block_minutes(1440) == 30.0
    assert segment_block_minutes(240) == 5.0
    assert segment_block_minutes(60) == 1.0
    assert segment_block_minutes(1) == 1.0


def test_merge_segments_sums_volume():
    a = dict(Anchor_Time=pd.Timestamp("2026-04-01 08:00"), Price_Index=[100, 110],
             VP_Values_Bull=[1.0, 2.0], VP_Values_Bear=[3.0, 4.0])
    b = dict(Anchor_Time=pd.Timestamp("2026-04-01 09:00"), Price_Index=[110, 120],
             VP_Values_Bull=[5.0, 6.0], VP_Values_Bear=[7.0, 8.0])
    m = Merge_Segments([a, b])[0]
    assert m["Price_Index"] == [100, 110, 120]
    assert m["VP_Values_Bull"] == [1.0, 7.0, 6.0]
    assert m["VP_Values_Bear"] == [3.0, 11.0, 8.0]
    assert m["VP_Poc"] == 110.0


def test_vp_candle_split_present_and_matches_total():
    from numora_quant._quant_core_calculation._1_data_n_research.features._tpo_compute import Segmented_TPO
    idx = pd.date_range("2026-04-01 08:00", periods=60, freq="1min", tz="Asia/Makassar")
    df = pd.DataFrame({
        "datetime": idx, "open": 100.0, "high": 105.0, "low": 95.0,
        "close": [101.0, 99.0] * 30, "volume": 10.0,
    })
    r = Segmented_TPO(df, "BTCUSDT", "30min", 1000, 70, 24)[0]
    bull, bear = sum(r["VPC_Bull"]), sum(r["VPC_Bear"])
    assert abs(bull - 300.0) < 1e-6 and abs(bear - 300.0) < 1e-6


def test_dev_split_columns_and_profile_stats():
    import pandas as pd
    from numora_quant._quant_core_calculation._1_data_n_research.features._tpo_compute import Segmented_TPO
    from numora_quant._quant_core_visual._1_data_n_research.figures.tpo_figures import _profile_stats
    assert _profile_stats([1, 2, 3], [1.0, 5.0, 2.0])[0] == 2
    assert _profile_stats([1, 2], [0.0, 0.0])[0] is None


def test_tpo_median():
    from numora_quant._quant_core_calculation._1_data_n_research.features._tpo_compute import tpo_median_price
    from numora_quant._quant_core_visual._1_data_n_research.figures.tpo_figures import tpo_median_level
    assert tpo_median_price({10: 1, 20: 1, 30: 1, 40: 1}) == 20.0
    assert tpo_median_price({10: 5, 20: 1, 30: 1}) == 10.0
    assert tpo_median_price({}) == 0.0
    assert tpo_median_level([10, 20, 30], [1, 1, 5]) == 30


def test_subplot_session_figure_slots():
    import pandas as pd, plotly.graph_objects as go
    from numora_quant._quant_core_visual._1_data_n_research.figures.tpo_figures import Subplot_Session_Figure
    item = {"Price_Index": [100, 110, 120], "TPO_Values": [1, 3, 2], "TPO_Poc": 110, "TPO_Vah": 120, "TPO_Val": 100,
            "VP_Values_Bull": [1.0, 4.0, 2.0], "VP_Values_Bear": [2.0, 1.0, 3.0]}
    from plotly.subplots import make_subplots
    fig = make_subplots(rows=1, cols=1)
    fig = Subplot_Session_Figure(fig, item, pd.Timestamp("2026-04-01"), 1, first_slot=0,
                                 show_tpo=True, show_vp=True, show_delta=True, source="aggressor")
    names = [t.name for t in fig.data]
    assert names == ["Session VP", "Session TPO", "Session TPO angka", "Session Delta"]
    assert Subplot_Session_Figure(go.Figure(), item, pd.Timestamp("2026-04-01"), 1).data == ()


def test_line_style_helper_default_and_custom():
    from numora_quant._quant_core_visual._1_data_n_research.figures import tpo_figures as t
    assert t._hex_rgba("#ff0000", 0.5) == "rgba(255,0,0,0.50)"
    base = t.line_style(None, "POC", "#ffffff", 1.5, "solid")
    custom = t.line_style({"POC": dict(color="#00ff00", opacity=0.4, width=3, dash="dash")}, "POC", "#ffffff", 1.5, "solid")
    assert custom["width"] == 3 and custom["dash"] == "dash" and "0,255,0" in custom["color"]
    keep = t.line_style({"POC": dict(color="#00ff00", opacity=0.4, width=3, dash="dash")}, "POC", "rgba(1,2,3,1)", 1.5, "solid", keep_color=True)
    assert "1,2,3" in keep["color"] and keep["width"] == 3
    assert base["width"] == 1.5


def test_diagonal_imbalance_threshold():
    from numora_quant._quant_core_visual._1_data_n_research.figures.tpo_figures import diagonal_imbalance
    bear, bull = [10.0, 5.07, 1.0], [1.0, 6.0, 1.81]
    bear_f, bull_f = diagonal_imbalance(bear, bull, 2.5)
    assert bear_f == [False, True, False]      # 5.07 >= 2.5 x 1.81
    assert bull_f == [False, False, False]
    assert diagonal_imbalance(bear, bull, 3.0)[0] == [False, False, False]
    assert diagonal_imbalance([1.0, 0.0], [0.0, 4.0], 3.0)[1] == [False, True]
    assert diagonal_imbalance([0.0, 0.0], [0.0, 4.0], 3.0)[1] == [False, False]


def test_imbalance_zones_start_and_end():
    import pandas as pd
    from numora_quant._quant_core_visual._1_data_n_research.figures.tpo_figures import imbalance_zones
    t = [pd.Timestamp("2026-04-01 08:00") + pd.Timedelta(minutes=30 * i) for i in range(3)]
    end = pd.Timestamp("2026-04-02 08:00")
    item = {"Price_Index": [100, 110], "TPO_Positions": [[t[0]], [t[0], t[2]]],
            "TPO_Positions_Bear_Vol": [[9.0], [0.0, 0.0]], "TPO_Positions_Bull_Vol": [[0.0], [1.0, 20.0]]}
    # bear[100]=9 >= 3 x bull[110]=1 sejak bracket 1, hilang saat bull[110] jadi 21
    zones = imbalance_zones(item, 3.0, end)
    assert ("bear", 100, t[0], t[2]) in zones
    assert [z for z in zones if z[0] == "bull"] == []


def test_figure_batch_sama_dengan_penambahan_satu_per_satu():
    import json

    import plotly.graph_objects as go
    from plotly.subplots import make_subplots

    from numora_quant._quant_core_visual._1_data_n_research.figures.figure_batch import FigureBatch

    def isi(target):
        target.add_trace(go.Bar(x=[1, 2], y=[3, 4], orientation="h"), row=1, col=2)
        target.add_trace(go.Scatter(x=[1], y=[2]), row=1, col=1)
        target.add_shape(type="line", xref="x1", yref="y1", x0=0, x1=1, y0=1, y1=1, line=dict(width=1))
        target.add_annotation(x=1, y=1, text="a", showarrow=False)

    def dasar():
        fig = make_subplots(rows=1, cols=2, shared_yaxes=True)
        fig.add_hline(y=1, row=1, col="all")
        return fig

    langsung = dasar()
    isi(langsung)
    batch = FigureBatch(dasar())
    isi(batch)
    assert json.loads(batch.build().to_json()) == json.loads(langsung.to_json())


def test_cache_segmented_tpo_ikut_berubah_saat_data_berubah():
    from numora_quant._quant_core_calculation._1_data_n_research.features import _tpo_compute as tc

    t = pd.date_range("2026-04-01 08:00", periods=60, freq="1min", tz="Asia/Makassar")
    k = pd.DataFrame(dict(datetime=t, open=100.0, high=130.0, low=90.0, close=110.0, volume=10.0))
    agg = pd.DataFrame(dict(datetime=t, price=100.0, quantity=1.0, is_buyer_maker="true"))
    args = ("BTCUSDT", "30min", 100, 70)

    def total_bear(a):
        hasil = tc.Segmented_TPO(k, *args, df_aggTrades=a, minutes=60)
        return sum(sum(r["VP_Values_Bear"]) for r in hasil)

    assert total_bear(agg) == 60
    assert total_bear(agg.copy()) == 60            # dari cache
    ubah = agg.copy()
    ubah.loc[0, "quantity"] = 5.0
    assert total_bear(ubah) == 64                  # data berubah -> dihitung ulang
    beli = agg.copy()
    beli["is_buyer_maker"] = beli["is_buyer_maker"].astype("category").cat.rename_categories({"true": "false"})
    assert total_bear(beli) == 0

    pertama = tc.Segmented_TPO(k, *args, df_aggTrades=agg, minutes=60)
    pertama[0]["Anchor_Time"] = "diubah"
    assert tc.Segmented_TPO(k, *args, df_aggTrades=agg, minutes=60)[0]["Anchor_Time"] != "diubah"
