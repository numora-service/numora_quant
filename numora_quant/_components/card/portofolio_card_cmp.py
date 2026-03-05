import reflex as rx
from numora_quant.exchange._state.user_state import User_State
import json

class Portofolio_Card(rx.ComponentState):
    title_data              : str   = ""
    porto_data              : str  = ""
    ChartVal_data_Key       : str   = ""
    Selected_Porto_Segment  : str = "day"
    
    @rx.var
    def Selected_Porto_ChartData(self)->list:
        # if(len(self.porto_data) == 0):
        #     return[]
        try:
            # JSON_porto_data:dict    = json.loads(self.porto_data)
            # segment:dict            = JSON_porto_data.get(self.Selected_Porto_Segment)
            # List_ChartData          = segment.get(self.ChartVal_data_Key)
            # return List_ChartData
            return json.loads(self.porto_data).get(self.Selected_Porto_Segment).get(self.ChartVal_data_Key)
        except(KeyError, TypeError):
            return []
   
    
    # @rx.var
    # def Selected_Porto_EndValue(self)->str:
    #     # if(not self.porto_data):
    #     #     return "0"
    #     try:
    #         return self.porto_data[self.Selected_Porto_Segment][self.ChartVal_data_Key][-1]['value']
    #     except(KeyError, TypeError):
    #         return "0"
    # @rx.event
    # def TEST(self, porto_data: dict):

            
    #         try:
           
    #             Segment:dict    = porto_data.get(self.Selected_Porto_Segment, {})
    #             ArrayData:list  = Segment.get(self.ChartVal_data_Key, [])
    #             self.DisplayData = ArrayData
    #             # return User_State.set_Porto_ChartData(cls.Selected_Porto_Segment, cls.ChartVal_data_Key)
                
    #         except(KeyError, TypeError):
    #             return []
     
    @classmethod
    def get_component(cls, **props):
        
        
        title_data          = props.pop("title_data"          , cls.title_data    )
        porto_data          = props.pop("porto_data"          , cls.porto_data   )
        ChartVal_data_Key   = props.pop("ChartVal_data_Key"   , cls.ChartVal_data_Key)
        
        
        cls.__fields__["title_data"].default = title_data
        cls.__fields__["ChartVal_data_Key"].default = ChartVal_data_Key 
        cls.__fields__["porto_data"].default = porto_data 
        
        def TEST(porto_data: str):
            try:
                JSON_DATAs:dict = json.loads(porto_data)
                Segment:dict    = JSON_DATAs.get(cls.Selected_Porto_Segment, {})
                ArrayData:list  = Segment.get(cls.ChartVal_data_Key, [])
                return ArrayData
                # return User_State.set_Porto_ChartData(cls.Selected_Porto_Segment, cls.ChartVal_data_Key)
                
            except(KeyError, TypeError):
                return []
        
        CMP = rx.fragment(
            rx.card(
                    rx.grid(
                        rx.heading(
                            cls.title_data,
                            as_     = "h2",
                            size    = "5"
                        ),
                        rx.text(
                            # TEST(porto_data),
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
                        ),
                        rx.recharts.x_axis(
                            data_key            = "time", 
                            hide                = True
                        ),
                        rx.recharts.y_axis(
                            hide                = True
                        ),

                        data    = TEST(porto_data),
                        width   = "100%",
                        height  = 250,
                        margin  = {"top": 0, "right": 0, "bottom": 0, "left": 0},
                    ),
                     
                ),
                
                 rx.box(
                    rx.segmented_control.root(
                        rx.segmented_control.item("1D",  value="day"),
                        rx.segmented_control.item("1W",  value="week"),
                        rx.segmented_control.item("1M",  value="month"),
                        rx.segmented_control.item("All", value="all"),
                        
                        on_change       = cls.setvar("Selected_Porto_Segment"),
                        value           = cls.Selected_Porto_Segment,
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
        )
        return CMP
           