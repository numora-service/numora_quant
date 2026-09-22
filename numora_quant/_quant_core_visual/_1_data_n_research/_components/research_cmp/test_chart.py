import reflex as rx
import plotly.graph_objects as go
# from reflex.components.plotly.plotly import Point
from typing import Any, List, Dict


# https://github.com/orgs/reflex-dev/discussions/2845


from pydantic import BaseModel
from reflex_components_plotly.plotly import Plotly
from reflex.vars.object import ObjectVar

# 1. Define the structural shape using BaseModel for type-hinting
class PlotlyClickEvent(BaseModel):
    event: Any
    points: List[Dict[str, Any]]

# 2. Map raw JS arguments (e0) to the backend payload using rx.Var
def _on_click_signature(e0: ObjectVar[PlotlyClickEvent]) -> List[Any]:
    return [
        # Extracts raw properties from the first JS argument 'e0'
        rx.Var(_js_expr=f"{e0}.event"),
        rx.Var(_js_expr=f"{e0}.points || []"),
    ]

# 3. Create the custom Component extending Plotly
class PlotlyTriggers(Plotly):
    # Bind the signature function to the event trigger name
    on_click: rx.EventHandler[_on_click_signature]

    def get_event_triggers(self) -> dict[str, Any]:
        # Bind cleanly back to the base wrapper event mappings
        triggers = super().get_event_triggers()
        triggers["on_click"] = _on_click_signature
        return triggers
    

    def _get_custom_code(self) -> str | None:
        return """
        // Extract only relevant data from the points to minimize payload size and avoid circular references
        const extractPoints2 = (points) => {
            if (!points) return [];
            console.log("✅ extractPoints2: ", points);
            return points.map(point => {
                return {
                    x: point.x,
                    y: point.y,
                    curveNumber: point.curveNumber,
                    pointNumber: point.pointNumber,
                    pointIndex: point.pointIndex,
                    'marker.color': point['marker.color'],
                    'marker.size': point['marker.size'],
                    bbox: point.bbox ? {
                        x0: point.bbox.x0,
                        x1: point.bbox.x1,
                        y0: point.bbox.y0,
                        y1: point.bbox.y1,
                    } : null
                };
            });
        };
        """

plotly_triger = PlotlyTriggers.create



class TestPlotlyState(rx.State):

    log: str = "Belum ada event"
    Klik: int = 0

    @rx.event
    def handle_click(self, points: list[dict[str, Any]]):
        print(f"\n✅ CLICK MASUK KE BACKEND: {points}", flush=True)
        self.log = f"Click masuk: {points}"

    @rx.event
    def handle_selected(self, data):
        print(f"\n✅ SELECT MASUK KE BACKEND: {data}", flush=True)
        self.log = f"Select masuk: {data}"
    
    @rx.event
    def diklik(self):
        print(f"\n✅ SELECT MASUK KE BACKEND: KLIK", flush=True)
        self.Klik += 1
        self.log = f"Saya diklik {self.Klik}"

# print(f"\n✅ {TestPlotlyState.handle_click}", flush=True)

def test_figure() -> go.Figure:
    fig = go.Figure()

    fig.add_trace(
        go.Scatter(
            x=[1, 2, 3, 4, 5],
            y=[10, 25, 15, 30, 20],
            mode="markers",
            marker=dict(
                size=25,
                color="yellow",
            ),
            hoverinfo="x+y",
        )
    )

    fig.update_layout(
        clickmode="event+select",
        template="plotly_dark",
       
        hovermode="closest",
        uirevision="test-chart",
        height=500,
    )

    return fig


def plotly_event_test() -> rx.Component:
    return rx.vstack(
        rx.heading("Test rx.plotly event"),
        rx.text(TestPlotlyState.log),

        plotly_triger(
            data=test_figure(),
            width="700px",
            height="500px",
            # on_after_plot = TestPlotlyState.handle_click,
            on_click= lambda points: TestPlotlyState.handle_click(points),
            on_selected= lambda points: TestPlotlyState.handle_click(points),
            on_hover= lambda points: TestPlotlyState.handle_click(points),
            
            key="test-chart",
            config={
                "staticPlot": False,
            }
        ),
        
        rx.button(
            on_click=TestPlotlyState.diklik,
        ),

        spacing="4",
        padding="2em",
    )