# 自定义 SegmentedWidget 组件
from typing import TYPE_CHECKING

from PySide6.QtCore import QRectF
from PySide6.QtGui import QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget
from qfluentwidgets import SegmentedWidget, setCustomStyleSheet, themeColor

from app.common.theme import Radius, theme_palette

if TYPE_CHECKING:
    from PySide6.QtGui import QPaintEvent

# qfluentwidgets SegmentedWidget 自带底色和边框，关掉后只保留 paintEvent 自绘的外框
_QSS = """
    SegmentedWidget {
        background: transparent;
        border: none;
    }
"""


class CustomSegmentedWidget(SegmentedWidget):
    """自定义 SegmentedWidget，带有圆角外框和选中高亮效果。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._apply_style()

    def _apply_style(self):
        """应用自定义 QSS 样式。"""
        setCustomStyleSheet(self, _QSS, _QSS)

    def paintEvent(self, e: "QPaintEvent"):
        """自定义绘制：外框 + 分割线 + 选中高亮滑块。"""
        # 跳过 SegmentedWidget 默认背景与底部短条，避免被自绘外框和滑块重复覆盖
        QWidget.paintEvent(self, e)

        # 验证是否有项目
        if not hasattr(self, "items") or not self.items:
            return

        painter = QPainter(self)
        painter.setRenderHints(QPainter.Antialiasing)

        p = theme_palette()

        # 1. 绘制外框
        painter.setPen(QPen(p.border, 1))
        painter.setBrush(p.fill_subtle)
        rect_all = self.rect().adjusted(1, 1, -1, -1)
        painter.drawRoundedRect(rect_all, Radius.CONTROL, Radius.CONTROL)

        # 2. 绘制分割线
        items = list(self.items.values())
        for i in range(len(items) - 1):
            item_rect = items[i].geometry()
            x = item_rect.right()
            painter.drawLine(x, rect_all.top(), x, rect_all.bottom())

        # 3. 绘制选中高亮滑块
        if not self.currentItem():
            return

        c = themeColor()
        painter.setPen(QPen(c, 1.5))
        painter.setBrush(p.surface)

        item = self.currentItem()
        slidex = int(self.slideAni.value())
        rect_active = QRectF(slidex + 1, 1, item.width() - 2, self.height() - 2)

        # 判断边缘位置
        is_left_edge = slidex <= self.rect().left() + 2
        is_right_edge = slidex + item.width() >= self.rect().right() - 2

        path = QPainterPath()
        radius = float(Radius.CONTROL)

        if is_left_edge and is_right_edge:
            path.addRoundedRect(rect_active, radius, radius)
        else:
            x, y, w, h = rect_active.x(), rect_active.y(), rect_active.width(), rect_active.height()
            # 手动构建路径：左边缘圆角，右边缘直角（或反之）
            path.moveTo(x + (radius if is_left_edge else 0), y)

            if is_right_edge:
                path.lineTo(x + w - radius, y)
                path.arcTo(x + w - 2 * radius, y, 2 * radius, 2 * radius, 90, -90)
                path.lineTo(x + w, y + h - radius)
                path.arcTo(x + w - 2 * radius, y + h - 2 * radius, 2 * radius, 2 * radius, 0, -90)
            else:
                path.lineTo(x + w, y)
                path.lineTo(x + w, y + h)

            if is_left_edge:
                path.lineTo(x + radius, y + h)
                path.arcTo(x, y + h - 2 * radius, 2 * radius, 2 * radius, 270, -90)
                path.lineTo(x, y + radius)
                path.arcTo(x, y, 2 * radius, 2 * radius, 180, -90)
            else:
                path.lineTo(x, y + h)
                path.lineTo(x, y)

        painter.drawPath(path)
