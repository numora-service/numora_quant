import reflex as rx
class Portofolio_Card(rx.ComponentState):
     
     
     
    @classmethod
    def get_component(cls, **props):
        return rx.fragment(
            rx.card(
                    rx.grid(
                        rx.heading(
                            "Balance",
                            as_ = "h2",
                            size="5"
                        ),
                        rx.text(
                            # Account_State.Selected_Porto_EndValue,
                            size="8",
                            align="right",
                        ),
                        
                        grid_template_columns   = "1fr 1fr", 
                        spacing="1",
                        padding="19px",
                        position="relative"
                    ),

               
               
                rx.box(
                    rx.recharts.area_chart(
                        rx.recharts.area(
                            data_key="value",
                            type_="natural",
                            hide=True,
                            animation_duration=800,
                            stroke_width=3,
                            base_line=0
                        ),
                        rx.recharts.x_axis(
                            data_key="time", 
                            hide=True
                        ),
                        rx.recharts.y_axis(
                            hide=True
                        ),
                        rx.recharts.graphing_tooltip(),
                        
                        # data=Account_State.Selected_Porto_ChartData,
                        width="100%",
                        height=250,
                        # fill="#00FFFF",         # Warna isian area bawahnya
                        # fill_opacity=0.2,       # Transparansi 20% agar tidak norak (Elegan!)
                        
                        
                        
                        margin={"top": 0, "right": 0, "bottom": 0, "left": 0},
                    ),
                    # background = "white"
                     
                ),
                
                 rx.box(
                    rx.segmented_control.root(
                        rx.segmented_control.item("1D", value="day"),
                        rx.segmented_control.item("1W", value="week"),
                        rx.segmented_control.item("1M", value="month"),
                        rx.segmented_control.item("All", value="all"),
                        # on_change=Account_State.setvar("Selected_Porto_Segment"),
                        default_value="day",
                        # value=Account_State.Selected_Porto_Segment
                    ),

                    position="absolute", # ganti ke Grid
                    bottom = "0",
                    left="0",
                    padding="15px",
                ),
                
                
                size="2",
                padding="0",
            ),
        )
           