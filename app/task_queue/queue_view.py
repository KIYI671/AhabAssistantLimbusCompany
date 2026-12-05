from collections.abc import Callable

from PySide6.QtCore import QT_TRANSLATE_NOOP, QItemSelectionModel, QModelIndex, Qt, Signal
from PySide6.QtWidgets import QAbstractItemDelegate, QAbstractItemView, QLineEdit
from qfluentwidgets import Action, ListView, RoundMenu
from qfluentwidgets import FluentIcon as FIF

from app.task_queue.queue_delegate import TaskItemDelegate
from app.task_queue.queue_model import ID_ROLE, RUNNING_ROLE, TaskListModel
from app.task_queue.texts import action_tooltips, task_type_name, tr
from module.config.task_queue import TASK_TYPES


class TaskListView(ListView):
    taskSelected = Signal(str)

    def __init__(self, model: TaskListModel, parent=None):
        super().__init__(parent)
        self.task_model = model
        self.delegate = TaskItemDelegate(
            self,
            id_role=ID_ROLE,
            running_role=RUNNING_ROLE,
            action_tooltips=action_tooltips,
        )
        self.setItemDelegate(self.delegate)
        self.setModel(model)

        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.setDropIndicatorShown(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.DefaultContextMenu)
        self.setUniformItemSizes(True)
        self.setMouseTracking(True)

        self.delegate.actionTriggered.connect(self._on_action_triggered)
        self.task_model.editableChanged.connect(self._on_editable_changed)
        self.task_model.taskMoved.connect(self.select_task)
        self.selectionModel().currentChanged.connect(self._on_current_changed)
        self._on_editable_changed(self.task_model.is_editable())

    def selected_id(self) -> str:
        idx = self.currentIndex()
        return str(self.task_model.data(idx, ID_ROLE) or "") if idx.isValid() else ""

    def select_task(self, task_id: str) -> bool:
        row = self.task_model.row_of(task_id)
        if row < 0:
            return False
        idx = self.task_model.index(row, 0)
        self.selectionModel().setCurrentIndex(
            idx,
            QItemSelectionModel.SelectionFlag.ClearAndSelect | QItemSelectionModel.SelectionFlag.Rows,
        )
        self.scrollTo(idx)
        return True

    def clear_task_selection(self) -> None:
        self.selectionModel().clearSelection()
        self.selectionModel().setCurrentIndex(QModelIndex(), QItemSelectionModel.SelectionFlag.NoUpdate)
        self.delegate.setSelectedRows([])
        self.viewport().update()

    def start_rename(self, task_id: str) -> None:
        if not self.task_model.is_editable():
            return
        row = self.task_model.row_of(task_id)
        if row < 0:
            return
        idx = self.task_model.index(row, 0)
        self.select_task(task_id)
        self.edit(idx)

    def _cancel_active_edit(self) -> None:
        idx = self.currentIndex()
        if idx.isValid():
            self.closePersistentEditor(idx)
        for editor in self.viewport().findChildren(QLineEdit):
            self.closeEditor(editor, QAbstractItemDelegate.EndEditHint.RevertModelCache)

    def _on_editable_changed(self, editable: bool) -> None:
        self.delegate.actions_enabled = editable
        self.setDragEnabled(editable)
        self.setAcceptDrops(editable)
        if not editable:
            self.delegate.hover_action = None
            self.viewport().unsetCursor()
            self._cancel_active_edit()
        self.viewport().update()

    def _on_current_changed(self, current: QModelIndex, _previous: QModelIndex) -> None:
        task_id = str(self.task_model.data(current, ID_ROLE) or "") if current.isValid() else ""
        self.taskSelected.emit(task_id)

    def _on_action_triggered(self, action: str, task_id: str) -> None:
        if not self.task_model.is_editable():
            return
        if action == "copy":
            clone = self.task_model.duplicate_task(task_id)
            if clone is not None:
                self.select_task(clone.id)
        elif action == "rename":
            self.start_rename(task_id)
        elif action == "delete":
            next_id = self.task_model.remove_task(task_id)
            if next_id:
                self.select_task(next_id)

    def selectionChanged(self, selected, deselected):
        super().selectionChanged(selected, deselected)
        # qfluentwidgets ListView 的 delegate.selectedRows 在行移动/删除后可能滞后，每次同步
        if self.selectionModel() is not None:
            self.delegate.setSelectedRows(self.selectionModel().selectedIndexes())
        self.viewport().update()

    def mouseMoveEvent(self, e):
        super().mouseMoveEvent(e)
        pos = e.position().toPoint()
        idx = self.indexAt(pos)
        hover = None
        if idx.isValid():
            selected = self.selectionModel().isSelected(idx)
            action = self.delegate.action_at(idx, self.visualRect(idx), pos, selected)
            if action is not None:
                hover = (idx.row(), action)
        if hover != self.delegate.hover_action:
            self.delegate.hover_action = hover
            self.viewport().setCursor(Qt.CursorShape.PointingHandCursor if hover else Qt.CursorShape.ArrowCursor)
            self.viewport().update()

    def mouseDoubleClickEvent(self, e):
        pos = e.position().toPoint()
        idx = self.indexAt(pos)
        if idx.isValid() and e.button() == Qt.MouseButton.LeftButton:
            rect = self.visualRect(idx)
            selected = self.selectionModel().isSelected(idx)
            if self.delegate.on_checkbox(rect, pos) or self.delegate.action_at(idx, rect, pos, selected) is not None:
                return
            if self.task_model.is_editable():
                self.edit(idx)
                return
        super().mouseDoubleClickEvent(e)

    def leaveEvent(self, e):
        super().leaveEvent(e)
        self.delegate.hover_action = None
        self.viewport().unsetCursor()
        self.viewport().update()

    def keyPressEvent(self, e):
        idx = self.currentIndex()
        if idx.isValid() and self.task_model.is_editable():
            task_id = str(self.task_model.data(idx, ID_ROLE) or "")
            if e.key() == Qt.Key.Key_Space:
                self.task_model.toggle_task(task_id)
                return
            if e.key() == Qt.Key.Key_Delete:
                next_id = self.task_model.remove_task(task_id)
                if next_id:
                    self.select_task(next_id)
                return
            if e.key() == Qt.Key.Key_F2:
                self.start_rename(task_id)
                return
        super().keyPressEvent(e)

    def contextMenuEvent(self, e):
        if not self.task_model.is_editable():
            return
        idx = self.indexAt(e.pos())
        menu = RoundMenu(parent=self)
        if idx.isValid():
            task_id = str(self.task_model.data(idx, ID_ROLE) or "")
            row = idx.row()
            self.select_task(task_id)
            rename = Action(FIF.EDIT, tr(QT_TRANSLATE_NOOP("TaskQueue", "重命名")))
            rename.triggered.connect(lambda: self.start_rename(task_id))
            copy = Action(FIF.COPY, tr(QT_TRANSLATE_NOOP("TaskQueue", "复制")))
            copy.triggered.connect(lambda: self._on_action_triggered("copy", task_id))
            up = Action(FIF.UP, tr(QT_TRANSLATE_NOOP("TaskQueue", "上移")))
            up.triggered.connect(lambda: self.task_model.move_task(task_id, -1))
            up.setEnabled(row > 0)
            down = Action(FIF.DOWN, tr(QT_TRANSLATE_NOOP("TaskQueue", "下移")))
            down.triggered.connect(lambda: self.task_model.move_task(task_id, 1))
            down.setEnabled(row < self.task_model.rowCount() - 1)
            delete = Action(FIF.DELETE, tr(QT_TRANSLATE_NOOP("TaskQueue", "删除")))
            delete.triggered.connect(lambda: self._on_action_triggered("delete", task_id))
            menu.addActions([rename, copy])
            menu.addSeparator()
            menu.addActions([up, down])
            menu.addSeparator()
            menu.addAction(delete)
            menu.addSeparator()

        add_menu = build_add_menu(self, self._add_and_select)
        add_menu.setTitle(tr(QT_TRANSLATE_NOOP("TaskQueue", "添加任务")))
        add_menu.setIcon(FIF.ADD)
        menu.addMenu(add_menu)
        menu.exec(e.globalPos())

    def _add_and_select(self, task_type: str) -> None:
        task = self.task_model.add_task(task_type)
        if task is not None:
            self.select_task(task.id)


def build_add_menu(parent, on_add: Callable[[str], object]) -> RoundMenu:
    menu = RoundMenu(parent=parent)
    for task_type in TASK_TYPES:
        action = Action(task_type_name(task_type))
        action.triggered.connect(lambda _=False, t=task_type: on_add(t))
        menu.addAction(action)
    return menu
