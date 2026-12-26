from enum import Enum
from typing import Callable

from PySide6.QtGui import QColor
from qfluentwidgets import FluentIconBase, Theme, getIconColor


class AppIcons(FluentIconBase, Enum):
    """qfluentwidgets 的 FluentIcon 里没有的图标，svg 在 assets/app/svgs/icons/<名字>_<black|white>.svg"""

    SETTING = "settings_regular"
    SETTING_FILLED = "settings_filled"
    QUESTION_CIRCLE = "question_circle_regular"

    def path(self, theme=Theme.AUTO):
        return f"assets/app/svgs/icons/{self.value}_{getIconColor(theme)}.svg"


class LiveColoredIcon(FluentIconBase):
    """每次绘制时才取颜色，跟随深浅主题和强调色切换；ColoredFluentIcon 的颜色在创建时就固定了"""

    def __init__(self, icon: FluentIconBase, color: Callable[[], QColor]):
        self.fluentIcon = icon
        self.color = color

    def path(self, theme=Theme.AUTO):
        return self.fluentIcon.path(theme)

    def render(self, painter, rect, theme=Theme.AUTO, indexes=None, **attributes):
        attributes["fill"] = self.color().name()
        super().render(painter, rect, theme, indexes, **attributes)
