from PySide6.QtCore import QT_TRANSLATE_NOOP, QCoreApplication, QRect, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QFrame, QHBoxLayout, QVBoxLayout
from qfluentwidgets import DropDownPushButton, PushButton, isDarkTheme, themeColor
from qfluentwidgets import FluentIcon as FIF
from qfluentwidgets.common.font import getFont

from app.base_tools import BaseSettingLayout
from app.task_queue.queue_delegate import TaskItemDelegate
from app.task_queue.queue_model import TaskListModel
from app.task_queue.queue_view import TaskListView, build_add_menu

WINDOW_SETTINGS_ID = "set_windows"


class WindowSettingsRow(QFrame):
    clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._text = QT_TRANSLATE_NOOP("TaskQueue", "窗口设置")
        self._display_text = self._text
        self._selected = False
        self._hovered = False
        self.setFixedHeight(TaskItemDelegate.ROW_HEIGHT + 2)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def set_selected(self, selected: bool) -> None:
        selected = bool(selected)
        if self._selected != selected:
            self._selected = selected
            self.update()

    def retranslateUi(self) -> None:
        self._display_text = QCoreApplication.translate("TaskQueue", self._text)
        self.update()

    def enterEvent(self, e):
        super().enterEvent(e)
        self._hovered = True
        self.update()

    def leaveEvent(self, e):
        super().leaveEvent(e)
        self._hovered = False
        self.update()

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(e)

    def paintEvent(self, _e):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = self.rect().adjusted(2, 1, -2, -1)
        is_dark = isDarkTheme()

        painter.setPen(Qt.NoPen)
        c = 255 if is_dark else 0
        alpha = 17 if self._selected else (12 if self._hovered else 0)
        painter.setBrush(QColor(c, c, c, alpha))
        painter.drawRoundedRect(rect, 4, 4)

        gear_size = TaskItemDelegate.GEAR_SIZE + 6
        gear = QRect(rect.right() - 6 - gear_size, rect.center().y() - gear_size // 2, gear_size, gear_size)
        icon_rect = gear.adjusted(3, 3, -3, -3)
        if self._selected:
            painter.setBrush(QColor(themeColor()))
            painter.drawRoundedRect(gear, 5, 5)
            FIF.SETTING.icon(color=QColor(255, 255, 255)).paint(painter, icon_rect)
        else:
            gear_gray = QColor(160, 160, 160) if is_dark else QColor(120, 120, 120)
            FIF.SETTING.icon(color=gear_gray).paint(painter, icon_rect)

        x = rect.x() + 10
        text_w = max(0, gear.left() - 8 - x)
        painter.setPen(QColor(255, 255, 255) if is_dark else QColor(0, 0, 0))
        painter.setFont(getFont(14))
        title = painter.fontMetrics().elidedText(self._display_text, Qt.ElideRight, text_w)
        painter.drawText(QRect(x, rect.y(), text_w, rect.height()), Qt.AlignVCenter, title)


class TaskQueuePanel(BaseSettingLayout):
    itemSelected = Signal(str)
    changed = Signal()

    def __init__(self, model: TaskListModel, parent=None):
        super().__init__(parent=parent)
        self.model = model
        self._current_id = WINDOW_SETTINGS_ID
        self.add_text = QT_TRANSLATE_NOOP("TaskQueue", "添加")
        self.select_all_text = QT_TRANSLATE_NOOP("NormalTextButton", "全选")
        self.clear_all_text = QT_TRANSLATE_NOOP("NormalTextButton", "清空")

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(2)

        self.window_row = WindowSettingsRow(self)
        layout.addWidget(self.window_row)

        self.queue_view = TaskListView(model, self)
        layout.addWidget(self.queue_view, stretch=1)

        footer = QHBoxLayout()
        footer.setContentsMargins(2, 4, 2, 0)
        footer.setSpacing(4)
        self.add_button = DropDownPushButton(FIF.ADD, "", self)
        self.add_button.setMenu(build_add_menu(self, self._add_task))
        self.select_all = PushButton(self)
        self.clear_all = PushButton(self)
        footer.addWidget(self.add_button)
        footer.addWidget(self.select_all, 1)
        footer.addWidget(self.clear_all, 1)
        layout.addLayout(footer)

        self.select_all.clicked.connect(lambda: self.model.set_all_enabled(True))
        self.clear_all.clicked.connect(lambda: self.model.set_all_enabled(False))
        self.model.changed.connect(self.changed)
        self.model.editableChanged.connect(self._sync_editable)
        self.model.rowsRemoved.connect(self._on_rows_removed)
        self.queue_view.taskSelected.connect(self._on_view_task_selected)
        self.window_row.clicked.connect(lambda: self.select(WINDOW_SETTINGS_ID))
        self._sync_editable(self.model.is_editable())
        self.retranslateUi()

    @property
    def current_id(self) -> str:
        return self._current_id

    def _add_task(self, task_type: str) -> None:
        task = self.model.add_task(task_type)
        if task is not None:
            self.select(task.id)

    def _sync_editable(self, editable: bool) -> None:
        self.add_button.setEnabled(editable)
        self.select_all.setEnabled(editable)
        self.clear_all.setEnabled(editable)

    def _on_rows_removed(self, _parent, _first, _last) -> None:
        if self.model.rowCount() == 0:
            self.select(WINDOW_SETTINGS_ID)
        elif self._current_id != WINDOW_SETTINGS_ID and self.model.find_task(self._current_id) is None:
            fallback = self.model.task_at(min(_first, self.model.rowCount() - 1))
            self.select(fallback.id if fallback is not None else WINDOW_SETTINGS_ID)

    def _on_view_task_selected(self, task_id: str) -> None:
        if not task_id:
            if self.model.rowCount() == 0:
                self.select(WINDOW_SETTINGS_ID)
            return
        self.select(task_id)

    def select(self, item_id: str) -> None:
        if item_id != WINDOW_SETTINGS_ID and self.model.row_of(item_id) >= 0:
            self._current_id = item_id
            self.window_row.set_selected(False)
            if self.queue_view.selected_id() != item_id:
                self.queue_view.select_task(item_id)
            self.itemSelected.emit(item_id)
            return
        self._current_id = WINDOW_SETTINGS_ID
        self.queue_view.clear_task_selection()
        self.window_row.set_selected(True)
        self.itemSelected.emit(WINDOW_SETTINGS_ID)

    def retranslateUi(self) -> None:
        self.add_button.setText(self.tr(self.add_text))
        self.add_button.setMenu(build_add_menu(self, self._add_task))
        self.select_all.setText(QCoreApplication.translate("NormalTextButton", self.select_all_text))
        self.clear_all.setText(QCoreApplication.translate("NormalTextButton", self.clear_all_text))
        self.window_row.retranslateUi()
        self.model.refresh_titles()

    def tr(self, text):
        return QCoreApplication.translate("TaskQueue", text)
