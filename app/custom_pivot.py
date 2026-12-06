from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget
from qfluentwidgets import Pivot, SegmentedWidget, setCustomStyleSheet, themeColor

from app.common.theme import Radius, Spacing, theme_palette


class FullWidthPivot(Pivot):
    """qfluentwidgets 的 Pivot，选中指示条铺满整个 item，底部多一条全宽分割线"""

    _INDICATOR_HEIGHT = 3
    _DIVIDER_WIDTH = 2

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


class FullWidthSegmentedWidget(SegmentedWidget):
    """qfluentwidgets 的 SegmentedWidget，选中指示条铺满整个 item（左右让出圆角），和顶部 Tab 一样"""

    _INDICATOR_HEIGHT = 3
    _HEIGHT = Spacing.XXL + Spacing.S
    # 文字到选中底块顶边和到指示条的距离相同；选择器要带 isSelected，否则比不过 pivot.qss 里的同名规则
    _ITEM_QSS = (
        "SegmentedItem[isSelected=true], SegmentedItem[isSelected=false] "
        f"{{ padding-top: 0px; padding-bottom: {_INDICATOR_HEIGHT * 2}px; margin: 0px; }}"
    )

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(self._HEIGHT)
        # 父类会在 item 正中画一段 16px 的短条，让它透明，再自己画全宽的
        transparent = QColor(Qt.GlobalColor.transparent)
        self.setIndicatorColor(transparent, transparent)

    def insertItem(self, index, routeKey, text, onClick=None, icon=None):
        item = super().insertItem(index, routeKey, text, onClick, icon)
        # 父类按 item.rect() 从顶上画选中底块，item 不和控件一样高时指示条会掉到底块外面
        if item is not None:
            item.setFixedHeight(self._HEIGHT)
            setCustomStyleSheet(item, self._ITEM_QSS, self._ITEM_QSS)
        return item

    def paintEvent(self, e):
        super().paintEvent(e)
        item = self.currentItem()
        if not item:
            return
        painter = QPainter(self)
        painter.setRenderHints(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(themeColor())
        x = self.slideAni.value() + Radius.CONTROL
        width = item.width() - 2 * Radius.CONTROL
        # 贴着选中底块的下边（父类的底块比 item 每边缩进 1px）
        y = item.geometry().bottom() - 1 - self._INDICATOR_HEIGHT
        painter.drawRoundedRect(QRectF(x, y, width, self._INDICATOR_HEIGHT), 1.5, 1.5)
