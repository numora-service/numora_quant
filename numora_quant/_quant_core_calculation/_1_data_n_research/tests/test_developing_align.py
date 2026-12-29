import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from numora_quant._quant_core_visual._1_data_n_research.figures.tpo_figures import Developing_Figure


def test_developing_lines_align_with_price_boxes():
    """Kotak harga p = [p - tick, p]: POC di tengah, VAH tepi atas, VAL tepi bawah; median tidak digeser."""
    dev = pd.DataFrame({"datetime": pd.to_datetime(["2026-04-01 08:00"]),
                        "vpbear_poc": [100.0], "vpbear_vah": [120.0], "vpbear_val": [90.0],
                        "tpo_median": [110.0]})
    item = {"TPO_Developing": dev, "Price_Index": [90, 100, 110, 120]}
    fig = Developing_Figure(make_subplots(rows=1, cols=1), [item], show_bear=True, show_median=True)
    assert {t.name: list(t.y)[0] for t in fig.data} == {
        "Dev Bear POC": 95.0, "Dev Bear VAH": 120.0, "Dev Bear VAL": 80.0, "Dev TPO Median": 110.0}


def test_median_is_middle_of_session_range():
    """Garis Median = (High - Low) / 2 + Low dari candle 1 menit, statis maupun developing."""
    from numora_quant._quant_core_calculation._1_data_n_research.features._tpo_compute import Segmented_TPO
    from numora_quant._quant_core_visual._1_data_n_research.figures.tpo_figures import Median_Figure

    k = pd.DataFrame({"datetime": pd.date_range("2026-04-01 08:00", periods=3, freq="1min"),
                      "open": [105.0, 130.0, 150.0], "high": [131.0, 180.0, 160.0],
                      "low": [101.0, 120.0, 125.0], "close": [130.0, 150.0, 140.0], "volume": [1.0, 1.0, 1.0]})
    items = Segmented_TPO(k, "BTCUSDT", "1min", 100, 70, minutes=60)
    dev = items[0]["TPO_Developing"]["tpo_median"].tolist()
    assert dev == [116.0, 140.5, 140.5]
    fig = Median_Figure(make_subplots(rows=1, cols=1), items, 60)
    assert fig.layout.shapes[0].y0 == 140.5
