import reflex as rx

class terminal_template_state(rx.State):
    Heading :str = "Dashboard"
    Tab_Segment :dict[str, list[str]] = {
        "": [],
        "data_n_research": ["data", "research"],
        "strategy_n_risk": ["strategy", "risk"],
        "backtest_n_optimize": ["backtest", "optimize"],
        "execution": [],
        "evaluation": [],
        "user": []
    }
    Tab_Segment_Default :dict[str, str] = {
        "": "",
        "data_n_research": "data",
        "strategy_n_risk": "strategy",
        "backtest_n_optimize": "backtest",
        "execution": "",
        "evaluation": "",
        "user": ""
    }
    Tab_Segment_icon :dict[str, str] = {
        "data": "database_zap",
        "research": "search",
        "strategy": "shield_check",
        "risk": "alert_triangle",
        "backtest": "flask_conical",
        "optimize": "settings",
        "": "circle",
    }
    
    
    @rx.var
    def terminal_slug(self) -> str:
        return self.router.page.params.get("terminal", "default_image")
    
    @rx.event
    def set_Header(self, title:str):
        self.Heading = title
        
    @rx.var
    def tab_params(self) -> str:
        return self.router.page.params.get("tab", "")
    
    @rx.var
    def terminal_params(self) -> str:
        return self.router.page.params.get("terminal", "No slug found") 
    
    @rx.var
    def segment_params(self) -> str:
        current_path    = self.router.page.full_raw_path
        segments        = current_path.split("/") 
        segment         = segments[-1].split("?")[0] 
        return segment
    
    @rx.var
    def show_segment_tabs(self) -> list[str]:
        return self.Tab_Segment.get(self.segment_params, [])
    
    # @rx.var
    
    # @rx.var
    # def segment_tabs_icon(self) -> str:
    #     return self.Tab_Segment_icon.get(self.tab_params, "circle")
  
    
    
    