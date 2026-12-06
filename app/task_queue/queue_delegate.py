from collections.abc import Callable

from PySide6.QtCore import QEvent, QModelIndex, QPoint, QRect, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPainter
from PySide6.QtWidgets import QStyle, QStyleOptionViewItem, QToolTip
from qfluentwidgets import FluentIcon as FIF
from qfluentwidgets import ListItemDelegate, isDarkTheme, themeColor
from qfluentwidgets.common.font import getFont


class TaskItemDelegate(ListItemDelegate):
    """紧凑列表行委托：勾选框、名称、悬停/选中时行内操作按钮与右侧设置齿轮。"""

    actionTriggered = Signal(str, str)

    ROW_HEIGHT = 30
    CHECK_X = 8
    CHECK_SIZE = 18
    GEAR_SIZE = 16
    ACTION_SIZE = 16
    ACTION_GAP = 10
    ACTIONS = ("copy", "rename", "delete")

    def __init__(
        self,
        parent,
        *,
        id_role: int,
        running_role: int,
        action_tooltips: Callable[[], dict[str, str]] | None = None,
    ):
        super().__init__(parent)
        self.margin = 1
        self._id_role = id_role
        self._running_role = running_role
        self._action_tooltips = action_tooltips
        self.actions_enabled = True
        self.hover_action: tuple[int, str] | None = None

    def content_rect(self, option_rect: QRect) -> QRect:
        return QRect(option_rect).adjusted(2, self.margin, -2, -self.margin)

    def gear_rect(self, row_rect: QRect) -> QRect:
        size = self.GEAR_SIZE + 6
        return QRect(row_rect.right() - 6 - size, row_rect.center().y() - size // 2, size, size)

    def action_rects(self, row_rect: QRect) -> dict[str, QRect]:
        rects: dict[str, QRect] = {}
        right = self.gear_rect(row_rect).left() - self.ACTION_GAP
        for name in reversed(self.ACTIONS):
            rects[name] = QRect(
                right - self.ACTION_SIZE,
                row_rect.center().y() - self.ACTION_SIZE // 2,
                self.ACTION_SIZE,
                self.ACTION_SIZE,
            )
            right -= self.ACTION_SIZE + self.ACTION_GAP
        return rects

    def checkbox_rect(self, row_rect: QRect) -> QRect:
        y = row_rect.center().y() - self.CHECK_SIZE // 2
        return QRect(row_rect.x() + self.CHECK_X, y, self.CHECK_SIZE, self.CHECK_SIZE)

    def _is_selected(self, option: QStyleOptionViewItem) -> bool:
        return bool(option.state & QStyle.StateFlag.State_Selected)

    def shows_actions(self, index: QModelIndex, selected: bool) -> bool:
        row = index.row()
        return (
            self.actions_enabled
            and index.data(Qt.ItemDataRole.CheckStateRole) is not None
            and (row == self.hoverRow or selected)
        )

    def action_at(self, index: QModelIndex, option_rect: QRect, pos: QPoint, selected: bool) -> str | None:
        if not self.shows_actions(index, selected):
            return None
        row_rect = self.content_rect(option_rect)
        for name, rect in self.action_rects(row_rect).items():
            if rect.adjusted(-4, -4, 4, 4).contains(pos):
                return name
        return None

    def on_checkbox(self, option_rect: QRect, pos: QPoint) -> bool:
        row_rect = self.content_rect(option_rect)
        return self.checkbox_rect(row_rect).adjusted(-4, -4, 4, 4).contains(pos)

    def sizeHint(self, option, index):
        return QSize(option.rect.width(), self.ROW_HEIGHT)

    def _paint_background(self, painter: QPainter, rect: QRect, row: int, selected: bool, running: bool, is_dark: bool) -> None:
        painter.setPen(Qt.NoPen)
        if running:
            accent = QColor(themeColor())
            accent.setAlpha(40 if is_dark else 28)
            painter.setBrush(accent)
        else:
            c = 255 if is_dark else 0
            alpha = 17 if selected else (12 if self.hoverRow == row else 0)
            painter.setBrush(QColor(c, c, c, alpha))
        painter.drawRoundedRect(rect, 4, 4)

    def _paint_gear(self, painter: QPainter, gear: QRect, selected: bool, is_dark: bool) -> None:
        icon_rect = gear.adjusted(3, 3, -3, -3)
        if selected:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(themeColor()))
            painter.drawRoundedRect(gear, 5, 5)
            FIF.SETTING.icon(color=QColor(255, 255, 255)).paint(painter, icon_rect)
            return
        gear_gray = QColor(160, 160, 160) if is_dark else QColor(120, 120, 120)
        FIF.SETTING.icon(color=gear_gray).paint(painter, icon_rect)

    def _paint_actions(self, painter: QPainter, rect: QRect, row: int, is_dark: bool) -> int:
        rects = self.action_rects(rect)
        icons = {"copy": FIF.COPY, "rename": FIF.EDIT, "delete": FIF.DELETE}
        gray = QColor(160, 160, 160) if is_dark else QColor(120, 120, 120)
        for name, icon in icons.items():
            action_rect = rects[name]
            hovered = self.hover_action == (row, name)
            if hovered:
                c = 255 if is_dark else 0
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(c, c, c, 24 if is_dark else 18))
                painter.drawRoundedRect(action_rect.adjusted(-4, -4, 4, 4), 4, 4)
            icon.icon(color=QColor(themeColor()) if hovered else gray).paint(painter, action_rect)
        return rects["copy"].left() - 8

    def _paint_title(
        self,
        painter: QPainter,
        rect: QRect,
        x: int,
        text_right: int,
        index: QModelIndex,
        running: bool,
        is_dark: bool,
    ) -> None:
        text_color = QColor(255, 255, 255) if is_dark else QColor(0, 0, 0)
        if index.data(Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.Unchecked:
            text_color.setAlpha(140)
        painter.setPen(text_color)
        painter.setFont(getFont(14, QFont.DemiBold if running else QFont.Normal))
        text_w = max(0, text_right - x)
        title = painter.fontMetrics().elidedText(index.data(Qt.ItemDataRole.DisplayRole) or "", Qt.ElideRight, text_w)
        painter.drawText(QRect(x, rect.y(), text_w, rect.height()), Qt.AlignVCenter, title)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: QModelIndex):
        rect = self.content_rect(option.rect)
        opt = QStyleOptionViewItem(option)
        opt.rect = rect
        row = index.row()
        selected = self._is_selected(option)
        running = bool(index.data(self._running_role))
        is_dark = isDarkTheme()

        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        self._paint_background(painter, rect, row, selected, running, is_dark)

        x = rect.x() + 10
        if index.data(Qt.ItemDataRole.CheckStateRole) is not None:
            opt.rect = QRect(rect.x() - 15 + self.CHECK_X, rect.y(), rect.width(), rect.height())
            self._drawCheckBox(painter, opt, index)
            x = rect.x() + self.CHECK_X + self.CHECK_SIZE + 10

        gear = self.gear_rect(rect)
        self._paint_gear(painter, gear, selected, is_dark)
        text_right = self._paint_actions(painter, rect, row, is_dark) if self.shows_actions(index, selected) else gear.left() - 8
        self._paint_title(painter, rect, x, text_right, index, running, is_dark)
        painter.restore()

    def editorEvent(self, event, model, option, index):
        etype = event.type()
        if etype not in (
            QEvent.Type.MouseButtonPress,
            QEvent.Type.MouseButtonRelease,
            QEvent.Type.MouseButtonDblClick,
        ):
            return super().editorEvent(event, model, option, index)
        if event.button() != Qt.MouseButton.LeftButton:
            return super().editorEvent(event, model, option, index)

        pos = event.position().toPoint()
        selected = self._is_selected(option)
        action = self.action_at(index, option.rect, pos, selected)
        if action is not None:
            if etype == QEvent.Type.MouseButtonRelease:
                task_id = index.data(self._id_role)
                if task_id:
                    self.actionTriggered.emit(action, str(task_id))
            # 吞掉 Press / Release / DblClick，防止双击行内按钮误进入改名编辑态
            return True

        if self.on_checkbox(option.rect, pos):
            if etype == QEvent.Type.MouseButtonRelease:
                current = index.data(Qt.ItemDataRole.CheckStateRole)
                new_state = Qt.CheckState.Unchecked if current == Qt.CheckState.Checked else Qt.CheckState.Checked
                model.setData(index, new_state, Qt.ItemDataRole.CheckStateRole)
            return True

        return super().editorEvent(event, model, option, index)

    def helpEvent(self, event, view, option, index):
        if event.type() == QEvent.Type.ToolTip and self._action_tooltips is not None:
            action = self.action_at(index, option.rect, event.pos(), self._is_selected(option))
            if action is not None:
                tip = self._action_tooltips().get(action, "")
                if tip:
                    QToolTip.showText(event.globalPos(), tip, view)
                    return True
            QToolTip.hideText()
            return True
        return super().helpEvent(event, view, option, index)
