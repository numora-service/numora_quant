import reflex as rx
from app.data.hype_api.user import user_packed_information 
# import json

print("HALOOOO SAYA DIPANGGIL")

# from typing import List
# from pydantic import BaseModel


# class HistoryPoint(BaseModel):
#     time: str   
#     value: str  


# class DayData(BaseModel):
#     vlm: str
#     accountValueHistory: str
#     pnlHistory: str
#     accountValueHistory_raw: List[HistoryPoint]
#     pnlHistory_raw: List[HistoryPoint]


# class Porto_Model(BaseModel):
#     day: DayData
#     week: DayData
#     month: DayData
#     all: DayData
#     PerpDay: DayData
#     PerpWeek: DayData
#     PerpMonth: DayData
    # PerpAll: DayData

class User_State(rx.State):
    Portofolio_Summaries:dict[str, dict[str, list[dict[str, str]]]] = {}
    Selected_Porto_Segment:str ="day"
    
     
    @rx.event
    def get_data_chosed_terminal(self): 
        if(len(self.Portofolio_Summaries) == 0): 
            self.Portofolio_Summaries   = user_packed_information()
            # print(self.Portofolio_Summaries) 
            
    # def Serialized_Portofolio_Summaries(self, data: dict)->str:
    #     try:
    #         return json.dumps(data)
    #     except(KeyError, TypeError):
    #         return "[]"
   
        
    @rx.var
    def Selected_Porto_ChartData(self)->list:
        if(len(self.Portofolio_Summaries) == 0):
            return[]
        try:
            # JSON_Portofolio_Summaries = json.loads(self.Portofolio_Summaries)
            return self.Portofolio_Summaries[self.Selected_Porto_Segment]['accountValueHistory_raw']
        except(KeyError, TypeError):
            return []
        
    @rx.var
    def Selected_Porto_ChartData_pnl(self)->list:
        if(len(self.Portofolio_Summaries) == 0):
            return[]
        
        try:
            # JSON_Portofolio_Summaries = json.loads(self.Portofolio_Summaries)
            return self.Portofolio_Summaries[self.Selected_Porto_Segment]['pnlHistory_raw']
        except(KeyError, TypeError):
            return []
    
    @rx.var
    def Selected_Porto_EndValue(self)->str:
        if(len(self.Portofolio_Summaries) == 0):
            return "0"
        try:
            # JSON_Portofolio_Summaries = json.loads(self.Portofolio_Summaries)
            return self.Portofolio_Summaries[self.Selected_Porto_Segment]['accountValueHistory']
        except(KeyError, TypeError):
            return "0"
        

    # def set_Porto_ChartData(self, Segment:str, data_key:str)->list:
    #     if(len(self.Portofolio_Summaries) == 0):
    #         return[]
    #     try:
    #         return self.Portofolio_Summaries[Segment][data_key]
    #     except(KeyError, TypeError):
    #         return []