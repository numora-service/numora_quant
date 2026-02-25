import reflex as rx
from .canvas_chart import CanvasState

@rx.page(route="/canvas2", title="Canvas Terminal")
def canvas_page() -> rx.Component:
    return rx.center(
        rx.vstack(
            # Suntikkan kode JS ke dalam halaman
            
            rx.script(src="/chart.js"), 
            
            rx.heading("Numora HTML5 Canvas", color="white"),
            rx.button(
                "Render Candle di Canvas", 
                on_click=CanvasState.draw_on_canvas, 
                color_scheme="cyan"
            ),
            
            # Ini adalah tag HTML5 murni <canvas>
            rx.el.canvas(
                id="numora_canvas", 
                width="800",   # Resolusi X
                height="400",  # Resolusi Y
                style={
                    "border": "1px solid #131722", 
                    "background_color": "#0b0e14",
                    "border_radius": "8px"
                }
            ),
            
            spacing="5",
            align="center",
            padding="2em",
            id="numora_canvas"
        ),
        background_color="#000000",
        min_height="100vh",
    )