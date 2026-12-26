from PySide6.QtGui import QIcon
from qfluentwidgets import FluentTitleBar, Theme, qconfig, setTheme, setThemeColor
from qfluentwidgets.components.widgets.frameless_window import FramelessWindow

from app.common.theme import TITLE_BAR_HEIGHT, render_qss
from app.common.ui_config import apply_font_config


class AALCWindow(FramelessWindow):
    """主程序和独立更新器共用的固定大小窗口。"""

    def __init__(self, theme_mode: str):
        super().__init__()
        apply_font_config()
        self.setTitleBar(FluentTitleBar(self))
        self.titleBar.setFixedHeight(TITLE_BAR_HEIGHT)
        self.setWindowIcon(QIcon("./assets/logo/my_icon_256X256.ico"))
        self.titleBar.maxBtn.hide()
        self.titleBar.maxBtn.setDisabled(True)
        self.titleBar.setDoubleClickEnabled(False)
        self.setResizeEnabled(False)

        setThemeColor("#9c080b")
        setTheme(getattr(Theme, theme_mode, Theme.AUTO))
        qconfig.themeChanged.connect(self._apply_theme_styles)
        self.ensurePolished()
        self._apply_theme_styles()

    def _apply_theme_styles(self):
        self.setStyleSheet(render_qss("AALCWindow { background-color: $window; }"))
