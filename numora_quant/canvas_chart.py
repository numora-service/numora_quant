import reflex as rx
import json

from app.data.hype_api.candle import candles_snapshot 

class CanvasState(rx.State):
    raw_data: list[dict] = [
        {"o": 100, "h": 130, "l": 90,  "c": 120},
        {"o": 120, "h": 140, "l": 110, "c": 115},
        {"o": 115, "h": 125, "l": 80,  "c": 85},
        {"o": 85,  "h": 110, "l": 80,  "c": 105},
        {"o": 105, "h": 150, "l": 100, "c": 140},
    ] 
     
    raw_data = candles_snapshot("HYPE", "1h", "2026-02-23")

    def draw_on_canvas(self):
        data_list = self.raw_data
        return rx.call_script(f"renderNumoraChart({data_list})")


# class CanvasState(rx.State):
#     raw_data: list[dict] = [] # Data dari algoritma tradingmu

#     def draw_on_canvas(self):
#         df = self.raw_data.copy()
#         if "Time" in df.columns:
#             df["Time"] = df["Time"].astype(str)
            
#         data_list = df.to_dict(orient="records")
#         return rx.call_script(f"renderNumoraChart({data_list})")
    

@rx.page(route="/canvas", title="Numora Terminal")
def canvas_page() -> rx.Component:
    return rx.center(
        rx.vstack(
            rx.heading("Numora Quant Terminal", color="white"),
            
            # Wadah Chart Responsif
            rx.el.div(
                id="chart-container", 
                style={
                    "width": "100%",          
                    "height": "80vh",         
                    "position": "relative",   # <-- SANGAT PENTING!
                    "border": "1px solid #2a2e39",
                    "border_radius": "8px",
                    "overflow": "hidden"      
                }
            ),
            
            rx.button("Render Data", on_click=CanvasState.draw_on_canvas, color_scheme="cyan"),
            
            width="100%",                     # Pastikan vstack juga 100%
            max_width="1400px",               # Batas maksimal agar di monitor ultrawide tidak terlalu melar
            padding="2em",
            spacing="4",
            align="center"
        ),
        background_color="#000000",
        min_height="100vh",
        width="100%"
    )