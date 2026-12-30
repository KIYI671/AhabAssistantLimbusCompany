from PySide6.QtCore import QCoreApplication, Signal
from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import DropDownPushButton, HorizontalSeparator, PushButton
from qfluentwidgets import FluentIcon as FIF

from app.base_tools import BaseSettingLayout
from app.common.theme import Spacing
from app.task_queue.queue_model import TaskListModel
from app.task_queue.queue_row import WindowSettingsRow
from app.task_queue.queue_view import TaskListView, build_add_menu

WINDOW_SETTINGS_ID = "set_windows"


class TaskQueuePanel(BaseSettingLayout):
    itemSelected = Signal(str)
    changed = Signal()

    def __init__(self, model: TaskListModel, parent=None):
        super().__init__(parent=parent)
        self.model = model
        self._current_id = WINDOW_SETTINGS_ID

        layout = QVBoxLayout(self)
        layout.setContentsMargins(Spacing.XS, Spacing.XS, Spacing.XS, Spacing.XS)
        layout.setSpacing(0)

        # 两条分割线外的窗口设置和全局开关每次运行都生效，不算任务、不参与排序，也不归全选/清空管
        self.window_row = WindowSettingsRow(self)
        layout.addWidget(self.window_row)
        layout.addSpacing(Spacing.XS)
        layout.addWidget(HorizontalSeparator(self))
        layout.addSpacing(Spacing.XS)

        self.queue_view = TaskListView(model, self)
        layout.addWidget(self.queue_view, stretch=1)

        self.global_rows = QVBoxLayout()
        self.global_rows.setSpacing(0)
        layout.addLayout(self.global_rows)

        # 添加单独一行：和全选/清空挤一行会撑宽左栏，窄窗口下中栏放不下镜牢页
        layout.addSpacing(Spacing.XS)
        self.add_button = DropDownPushButton(FIF.ADD, "", self)
        self.add_button.setMenu(build_add_menu(self, self._add_task))
        layout.addWidget(self.add_button)
        footer = QHBoxLayout()
        footer.setContentsMargins(0, Spacing.XS, 0, 0)
        footer.setSpacing(Spacing.S)
        self.select_all = PushButton(self)
        self.clear_all = PushButton(self)
        footer.addWidget(self.select_all)
        footer.addWidget(self.clear_all)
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

    def add_global_row(self, row: QWidget) -> None:
        if self.global_rows.count() == 0:
            self.global_rows.addWidget(HorizontalSeparator(self))
            self.global_rows.addSpacing(Spacing.XS)
        self.global_rows.addWidget(row)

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
        self.add_button.setText(QCoreApplication.translate("TaskQueue", "添加"))
        self.add_button.setMenu(build_add_menu(self, self._add_task))
        self.select_all.setText(QCoreApplication.translate("NormalTextButton", "全选"))
        self.clear_all.setText(QCoreApplication.translate("NormalTextButton", "清空"))
        self.window_row.retranslateUi()
        self.queue_view.refresh_tooltips()
        self.model.refresh_titles()
