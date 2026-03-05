import reflex as rx
from app.data.hype_api.user import user_packed_information 
from pydantic import BaseModel
from typing import List, Dict
import json

print("HALOOOO SAYA DIPANGGIL")

class ChartData_Interface(BaseModel):
    time:str
    value:str

class Portofolio_Summaries_Interface(BaseModel):
    vlm: str
    accountValueHistory: str
    pnlHistory:str
    accountValueHistory_raw:List[ChartData_Interface]
    pnlHistory_raw:List[ChartData_Interface]
    
    

class User_State(rx.SharedState):
    # Portofolio_Summaries:dict[str, dict[str, Portofolio_Summaries_Interface]] = {}
    Portofolio_Summaries:str =""
    Selected_Porto_Segment:str ="day"
    
     
    @rx.event
    def get_data_chosed_terminal(self):
        if(len(self.Portofolio_Summaries) == 0):
            self.Portofolio_Summaries   = user_packed_information()
            # print(self.Portofolio_Summaries) 
   
        
    @rx.var
    def Selected_Porto_ChartData(self)->list:
        if(len(self.Portofolio_Summaries) == 0):
            return[]
        try:
            JSON_Portofolio_Summaries = json.loads(self.Portofolio_Summaries)
            return JSON_Portofolio_Summaries[self.Selected_Porto_Segment]['accountValueHistory_raw']
        except(KeyError, TypeError):
            return []
        
    @rx.var
    def Selected_Porto_ChartData_pnl(self)->list:
        if(len(self.Portofolio_Summaries) == 0):
            return[]
        
        try:
            JSON_Portofolio_Summaries = json.loads(self.Portofolio_Summaries)
            return JSON_Portofolio_Summaries[self.Selected_Porto_Segment]['pnlHistory_raw']
        except(KeyError, TypeError):
            return []
    
    @rx.var
    def Selected_Porto_EndValue(self)->str:
        if(len(self.Portofolio_Summaries) == 0):
            return "0"
        try:
            JSON_Portofolio_Summaries = json.loads(self.Portofolio_Summaries)
            return JSON_Portofolio_Summaries[self.Selected_Porto_Segment]['accountValueHistory']
        except(KeyError, TypeError):
            return "0"
        

    # def set_Porto_ChartData(self, Segment:str, data_key:str)->list:
    #     if(len(self.Portofolio_Summaries) == 0):
    #         return[]
    #     try:
    #         return self.Portofolio_Summaries[Segment][data_key]
    #     except(KeyError, TypeError):
    #         return []