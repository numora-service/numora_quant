"""Perakit figure sekali jalan.

`fig.add_trace` / `fig.add_shape` satu per satu membuat Plotly memvalidasi dan
menyalin ulang seluruh isi figure di setiap panggilan (biaya naik kuadratik,
belasan detik untuk chart per jam). FigureBatch menampung trace, shape dan
annotation dulu, lalu memasang semuanya sekaligus lewat `build()`.

Builder di tpo_figures.py tetap memakai `add_trace` / `add_shape` seperti biasa,
jadi bisa menerima go.Figure maupun FigureBatch.
"""
import plotly.graph_objects as go


class FigureBatch:
    def __init__(self, fig: go.Figure):
        self.fig = fig
        self._traces: list = []      # (trace, row, col)
        self._shapes: list = []
        self._annotations: list = []

    def add_trace(self, trace, row=None, col=None):
        self._traces.append((trace, row, col))
        return self

    def add_shape(self, **shape):
        for key in ("xref", "yref"):
            if shape.get(key) in ("x1", "y1"):      # Plotly menormalkan "x1" -> "x"
                shape[key] = shape[key][0]
        self._shapes.append(shape)
        return self

    def add_annotation(self, **annotation):
        self._annotations.append(annotation)
        return self

    # pengaturan layout / trace yang sudah terpasang (barmode, candle transparan, dll.)
    def update_layout(self, **kwargs):
        self.fig.update_layout(**kwargs)
        return self

    def update_traces(self, **kwargs):
        self.fig.update_traces(**kwargs)
        return self

    def build(self) -> go.Figure:
        """Pasang semua isi tampungan ke figure (urutan sama dengan urutan penambahan)."""
        fig = self.fig
        data = list(fig.to_plotly_json()["data"])
        for trace, row, col in self._traces:
            item = trace.to_plotly_json()
            if row is not None and col is not None:
                ref = fig.get_subplot(row, col)
                item["xaxis"] = ref.yaxis.anchor
                item["yaxis"] = ref.xaxis.anchor
            data.append(item)
        layout = fig.to_plotly_json()["layout"]
        if self._shapes:
            layout["shapes"] = list(layout.get("shapes", [])) + self._shapes
        if self._annotations:
            layout["annotations"] = list(layout.get("annotations", [])) + self._annotations
        out = go.Figure(dict(data=data, layout=layout), _validate=False)
        # grid subplot dibawa agar row/col masih bisa dipakai setelah build
        out.__dict__["_grid_ref"] = fig.__dict__.get("_grid_ref")
        out.__dict__["_grid_str"] = fig.__dict__.get("_grid_str")
        out._validate = True
        self._traces, self._shapes, self._annotations = [], [], []
        return out
