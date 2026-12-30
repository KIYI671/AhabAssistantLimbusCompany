from collections.abc import Callable

from PySide6.QtCore import QCoreApplication, QItemSelectionModel, QModelIndex, QSize, Qt, Signal
from PySide6.QtGui import QCursor, QDrag
from PySide6.QtWidgets import QAbstractItemView
from qfluentwidgets import Action, ListItemDelegate, ListView, RoundMenu, setCustomStyleSheet
from qfluentwidgets import FluentIcon as FIF

from app.base_combination import TASK_ROW_HEIGHT
from app.task_queue.queue_model import ID_ROLE, RUNNING_ROLE, TaskListModel
from app.task_queue.queue_row import TaskRow
from app.task_queue.texts import action_tooltips, task_type_name
from module.config.task_queue import TASK_TYPES


class RowWidgetDelegate(ListItemDelegate):
    # 每行由 setIndexWidget 放上的 TaskRow 自己画；这里再画会在控件下面叠一层文字和勾选框
    def paint(self, painter, option, index):
        pass

    def sizeHint(self, option, index):
        return QSize(option.rect.width(), TASK_ROW_HEIGHT)

    def updateEditorGeometry(self, editor, option, index):
        # ListItemDelegate 会给首列额外缩进，TaskRow 已经和上下两行共用边距。
        view = self.parent()
        assert isinstance(view, QAbstractItemView)
        editor.setGeometry(view.visualRect(index))


class TaskListView(ListView):
    taskSelected = Signal(str)

    def __init__(self, model: TaskListModel, parent=None):
        super().__init__(parent)
        self.task_model = model
        self.setItemDelegate(RowWidgetDelegate(self))
        # ListView 自带左右 4px padding，去掉后行的勾选框、文字和齿轮才能和上下的窗口设置、亚哈共鸣对齐
        qss = "ListView { padding: 0px; }"
        setCustomStyleSheet(self, qss, qss)
        self.setModel(model)

        self.setDragDropMode(QAbstractItemView.DragDropMode.InternalMove)
        self.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.setDropIndicatorShown(True)
        self.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.setUniformItemSizes(True)

        model.rowsInserted.connect(lambda _parent, first, last: self._attach_rows(first, last))
        model.dataChanged.connect(self._on_data_changed)
        model.editableChanged.connect(self._on_editable_changed)
        model.taskMoved.connect(self.select_task)
        self.selectionModel().currentChanged.connect(self._on_current_changed)
        self._attach_rows(0, model.rowCount() - 1)
        self._on_editable_changed(model.is_editable())

    def row_widget(self, row: int) -> TaskRow | None:
        widget = self.indexWidget(self.task_model.index(row, 0))
        return widget if isinstance(widget, TaskRow) else None

    def _rows(self) -> list[TaskRow]:
        return [w for row in range(self.task_model.rowCount()) if (w := self.row_widget(row)) is not None]

    def _attach_rows(self, first: int, last: int) -> None:
        tips = action_tooltips()
        for row in range(first, last + 1):
            idx = self.task_model.index(row, 0)
            widget = TaskRow(str(self.task_model.data(idx, ID_ROLE)), tips)
            widget.checkToggled.connect(self._on_check_toggled)
            widget.actionTriggered.connect(self._on_action_triggered)
            widget.gearClicked.connect(self._on_gear_clicked)
            widget.renamed.connect(self._on_renamed)
            self.setIndexWidget(idx, widget)
            self._refresh_row(row)
            widget.set_editable(self.task_model.is_editable())
        self._sync_selected()

    def _refresh_row(self, row: int) -> None:
        widget = self.row_widget(row)
        if widget is None:
            return
        idx = self.task_model.index(row, 0)
        widget.set_state(
            title=str(self.task_model.data(idx) or ""),
            checked=self.task_model.data(idx, Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.Checked,
            running=bool(self.task_model.data(idx, RUNNING_ROLE)),
        )

    def _on_data_changed(self, top: QModelIndex, bottom: QModelIndex, _roles=()) -> None:
        for row in range(top.row(), bottom.row() + 1):
            self._refresh_row(row)

    def refresh_tooltips(self) -> None:
        tips = action_tooltips()
        for widget in self._rows():
            widget.set_tooltips(tips)

    def _sync_selected(self) -> None:
        # selectionChanged 先于 currentChanged 发出，这里读 currentIndex 会拿到上一行
        selected = {idx.row() for idx in self.selectionModel().selectedIndexes()}
        for row in range(self.task_model.rowCount()):
            widget = self.row_widget(row)
            if widget is not None:
                widget.set_selected(row in selected)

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
        self._sync_selected()

    def start_rename(self, task_id: str) -> None:
        if not self.task_model.is_editable():
            return
        row = self.task_model.row_of(task_id)
        if row < 0:
            return
        self.select_task(task_id)
        widget = self.row_widget(row)
        if widget is not None:
            widget.begin_rename()

    def _on_renamed(self, task_id: str, text: str) -> None:
        row = self.task_model.row_of(task_id)
        if row >= 0:
            self.task_model.setData(self.task_model.index(row, 0), text, Qt.ItemDataRole.EditRole)
            self.setFocus()

    def _cancel_active_edit(self) -> None:
        for widget in self._rows():
            widget.cancel_rename()

    def _on_editable_changed(self, editable: bool) -> None:
        self.setDragEnabled(editable)
        self.setAcceptDrops(editable)
        if not editable:
            self._cancel_active_edit()
        for widget in self._rows():
            widget.set_editable(editable)

    def _on_current_changed(self, current: QModelIndex, _previous: QModelIndex) -> None:
        task_id = str(self.task_model.data(current, ID_ROLE) or "") if current.isValid() else ""
        self.taskSelected.emit(task_id)

    def _on_check_toggled(self, task_id: str, checked: bool) -> None:
        row = self.task_model.row_of(task_id)
        state = Qt.CheckState.Checked if checked else Qt.CheckState.Unchecked
        if row >= 0 and not self.task_model.setData(
            self.task_model.index(row, 0), state, Qt.ItemDataRole.CheckStateRole
        ):
            self._refresh_row(row)

    def _on_gear_clicked(self, task_id: str) -> None:
        self.select_task(task_id)
        # 齿轮是 checkable，点已选中行的齿轮会把它点灭，这里按选中状态重新同步
        self._sync_selected()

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
        self._sync_selected()

    def startDrag(self, supported_actions):
        idx = self.currentIndex()
        widget = self.indexWidget(idx)
        if widget is None:
            return
        drag = QDrag(self)
        drag.setMimeData(self.task_model.mimeData([idx]))
        # delegate 不画行，默认的拖动图是空白，改成整行截图
        drag.setPixmap(widget.grab())
        drag.setHotSpot(widget.mapFromGlobal(QCursor.pos()))
        # 行由 model 的 dropMimeData 移动；不走默认 startDrag，它在 MoveAction 后还可能删掉源行
        drag.exec(Qt.DropAction.MoveAction)

    def mouseDoubleClickEvent(self, e):
        idx = self.indexAt(e.position().toPoint())
        if idx.isValid() and e.button() == Qt.MouseButton.LeftButton:
            self.start_rename(str(self.task_model.data(idx, ID_ROLE) or ""))
            return
        super().mouseDoubleClickEvent(e)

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
            rename = Action(FIF.EDIT, QCoreApplication.translate("TaskQueue", "重命名"))
            rename.triggered.connect(lambda: self.start_rename(task_id))
            copy = Action(FIF.COPY, QCoreApplication.translate("TaskQueue", "复制"))
            copy.triggered.connect(lambda: self._on_action_triggered("copy", task_id))
            up = Action(FIF.UP, QCoreApplication.translate("TaskQueue", "上移"))
            up.triggered.connect(lambda: self.task_model.move_task(task_id, -1))
            up.setEnabled(row > 0)
            down = Action(FIF.DOWN, QCoreApplication.translate("TaskQueue", "下移"))
            down.triggered.connect(lambda: self.task_model.move_task(task_id, 1))
            down.setEnabled(row < self.task_model.rowCount() - 1)
            delete = Action(FIF.DELETE, QCoreApplication.translate("TaskQueue", "删除"))
            delete.triggered.connect(lambda: self._on_action_triggered("delete", task_id))
            menu.addActions([rename, copy])
            menu.addSeparator()
            menu.addActions([up, down])
            menu.addSeparator()
            menu.addAction(delete)
            menu.addSeparator()

        add_menu = build_add_menu(self, self._add_and_select)
        add_menu.setTitle(QCoreApplication.translate("TaskQueue", "添加任务"))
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
