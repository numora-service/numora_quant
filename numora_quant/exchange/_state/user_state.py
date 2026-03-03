import reflex as rx
from app.data.hype_api.user import user_packed_information 


class User_State(rx.State):
    Portofolio_Summaries:dict = {}
    Selected_Porto_Segment:str ="day"
    
     
    @rx.event
    def get_data_chosed_terminal(self):
        if(len(self.Portofolio_Summaries) == 0):
            self.Portofolio_Summaries   = user_packed_information()
            print(self.Portofolio_Summaries)
   
        
    @rx.var
    def Selected_Porto_ChartData(self)->list:
        if(len(self.Portofolio_Summaries) == 0):
            return[]
        try:
            return self.Portofolio_Summaries[self.Selected_Porto_Segment]['accountValueHistory_raw']
        except(KeyError, TypeError):
            return []
    
    @rx.var
    def Selected_Porto_EndValue(self)->str:
        if(len(self.Portofolio_Summaries) == 0):
            return "0"
        try:
            return self.Portofolio_Summaries[self.Selected_Porto_Segment]['accountValueHistory']
        except(KeyError, TypeError):
            return "0"