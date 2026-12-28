from PyQt6.QtWidgets import QWidget

from app.pages.base_page import BasePage


class PreventativeMaintenancePage(BasePage):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("PM's", parent)

