from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QPainter, QPen
from PySide6.QtWidgets import QWidget
from qfluentwidgets import Pivot, setCustomStyleSheet, themeColor

from app.common.theme import theme_palette


class FullWidthPivot(Pivot):
    """qfluentwidgets 的 Pivot，选中指示条铺满整个 item，底部多一条全宽分割线"""

    _INDICATOR_HEIGHT = 3
    _DIVIDER_WIDTH = 2

    def insertWidget(self, index, routeKey, widget, onClick=None):
        super().insertWidget(index, routeKey, widget, onClick)
        qss = "PivotItem[isSelected=true]:enabled { color: --ThemeColorPrimary; }"
        setCustomStyleSheet(widget, qss, qss)

    def paintEvent(self, e):
        QWidget.paintEvent(self, e)
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing)

        y = self.height() - self._INDICATOR_HEIGHT
        painter.setPen(QPen(theme_palette().divider, self._DIVIDER_WIDTH))
        painter.drawLine(0, y, self.width(), y)

        item = self.currentItem()
        if item:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(themeColor())
            painter.drawRoundedRect(QRectF(self.slideAni.value(), y, item.width(), self._INDICATOR_HEIGHT), 1, 1)
