import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from numora_quant._quant_core_visual._1_data_n_research.figures.tpo_figures import Developing_Figure


def test_developing_lines_align_with_price_boxes():
    """Kotak harga p = [p - tick, p]: POC di tengah, VAH tepi atas, VAL tepi bawah."""
    dev = pd.DataFrame({"datetime": pd.to_datetime(["2026-04-01 08:00"]),
                        "vpbear_poc": [100.0], "vpbear_vah": [120.0], "vpbear_val": [90.0],
                        "tpo_median": [110.0]})
    item = {"TPO_Developing": dev, "Price_Index": [90, 100, 110, 120]}
    fig = Developing_Figure(make_subplots(rows=1, cols=1), [item], show_bear=True, show_median=True)
    assert {t.name: list(t.y)[0] for t in fig.data} == {
        "Dev Bear POC": 95.0, "Dev Bear VAH": 120.0, "Dev Bear VAL": 80.0, "Dev TPO Median": 105.0}
