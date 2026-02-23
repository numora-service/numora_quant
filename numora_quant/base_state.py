import reflex as rx

class State(rx.State):
    """Memori Global Numora_Quant"""
    selected_exchange: str = ""

    def select_exchange(self, name: str):
        self.selected_exchange = name
        return rx.redirect("/terminal")