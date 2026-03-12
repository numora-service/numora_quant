import reflex as rx
from typing import List
from pydantic import BaseModel

    
class Portofolio_Card(rx.ComponentState):
    title_data              : str = "Balance"
    porto_data              : dict[str, dict[str, list[dict[str, str]]]] = None
    ChartVal_data_Key       : str = "accountValueHistory_raw"
    Selected_Porto_Segment  : str = "day"
    
    Chart_data              : list[dict[str, str]] = []
    Last_Value              : float = 0
    Porto_Color             : str = "accent"
     
    @rx.event
    def init(self, segment: str, chart_key: str, porto_data):
        self.porto_data = porto_data
        # print("Mounting Portofolio Card 2", porto_data)
        
        if self.porto_data and len(self.porto_data) != 0:
            self.Selected_Porto_Segment = segment
            self.ChartVal_data_Key = chart_key
            self.Chart_data = self.porto_data[self.Selected_Porto_Segment][self.ChartVal_data_Key]
            self.Last_Value = round(float(self.Chart_data[-1]["value"]),1)
            if(self.Last_Value < 0):
                self.Porto_Color = "red"
            else:
                self.Porto_Color = "accent"
    
    @rx.event
    def TestClick(self, value: str, ChartVal_data_Key: str, porto_data: dict):
        self.porto_data = porto_data
        
        if(len(self.porto_data) != 0):
            self.Selected_Porto_Segment = value
            self.ChartVal_data_Key = ChartVal_data_Key
            self.Chart_data = self.porto_data[self.Selected_Porto_Segment][self.ChartVal_data_Key]
            self.Last_Value = round(float(self.Chart_data[-1]["value"]),1)
            if(self.Last_Value < 0):
                self.Porto_Color = "red"
            else:
                self.Porto_Color = "accent"

    @rx.event
    def setvar(self, var_name: str):
        def setter(value): 
            setattr(self, var_name, value) 
        return setter

    @classmethod
    def get_component(cls, **props):
        
        title_data          = props.pop("title_data"          , cls.title_data    )
        porto_data          = props.pop("porto_data"          , cls.porto_data   )
        ChartVal_data_Key   = props.pop("ChartVal_data_Key"   , cls.ChartVal_data_Key)


        CMP = rx.fragment(
           
                rx.card(
                    rx.grid(
                        rx.heading(
                            title_data,
                            as_     = "h2",
                            size    = "5"
                        ),
                        rx.text(
                            cls.Last_Value,
                            0,
                            size    = "8",
                            align   = "right",
                        ),
                        
                        grid_template_columns   = "1fr 1fr", 
                        spacing                 = "1",
                        padding                 = "19px",
                        position                = "relative"
                    ),
               
                rx.box(
                    rx.recharts.area_chart(
                        rx.recharts.graphing_tooltip(),
                        rx.recharts.area(
                            animation_duration  = 800,
                            stroke_width        = 3,
                            base_line           = 0,
                            data_key            = "value",
                            type_               = "natural",
                            hide                = True,
                            stroke              = rx.color( cls.Porto_Color, 11),
                            fill                = rx.color( cls.Porto_Color, 5),
                        ),
                        rx.recharts.x_axis(
                            data_key            = "time", 
                            hide                = True
                        ),
                        rx.recharts.y_axis(
                            hide                = True
                        ),
                        
                        data    = cls.Chart_data,
                        width   = "100%",
                        height  = 250,
                        margin  = {"top": 0, "right": 0, "bottom": 0, "left": 0},
               
                    ),
                     
                ),
    
                rx.box(
                    rx.segmented_control.root(
                        rx.segmented_control.item("1D",  value="day", on_click=cls.TestClick("day", ChartVal_data_Key, porto_data) ),
                        rx.segmented_control.item("1W",  value="week", on_click=cls.TestClick("week", ChartVal_data_Key, porto_data) ),
                        rx.segmented_control.item("1M",  value="month", on_click=cls.TestClick("month", ChartVal_data_Key, porto_data) ),
                        rx.segmented_control.item("All", value="all", on_click=cls.TestClick("all", ChartVal_data_Key, porto_data) ),

                        # on_change       = cls.setvar("Selected_Porto_Segment"),
                        # value           = cls.Selected_Porto_Segment,
                        default_value   = "day",
                    ),

                    position    = "absolute",
                    bottom      = "0",
                    left        = "0",
                    padding     = "15px", 
                ),
                
                size    = "2",
                padding = "0",
                
                ),
        
            on_mount=[cls.init("day", ChartVal_data_Key, porto_data)],
            grid_area=title_data,
        )
        return CMP
           