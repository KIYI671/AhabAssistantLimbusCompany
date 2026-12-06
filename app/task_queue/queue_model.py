from collections.abc import Callable

from PySide6.QtCore import QAbstractListModel, QByteArray, QMimeData, QModelIndex, QObject, Qt, Signal

from module.config.task_queue import TaskBase
from module.task_queue.operations import TaskQueue

ID_ROLE = int(Qt.ItemDataRole.UserRole) + 1
RUNNING_ROLE = int(Qt.ItemDataRole.UserRole) + 2
TASK_ID_MIME = "application/x-aalc-task-id"


class TaskListModel(QAbstractListModel):
    changed = Signal()
    editableChanged = Signal(bool)
    taskMoved = Signal(str)

    def __init__(
        self,
        get_tasks: Callable[[], list[TaskBase]],
        type_name: Callable[[str], str],
        *,
        can_edit: Callable[[], bool] | None = None,
        parent: QObject | None = None,
    ):
        super().__init__(parent)
        self._get_tasks = get_tasks
        self._type_name = type_name
        self._can_edit = can_edit
        self._locked = False
        self._running_id = ""

    def _tasks(self) -> list[TaskBase]:
        return self._get_tasks()

    def _queue(self) -> TaskQueue:
        return TaskQueue(self._tasks(), self._type_name)

    def is_editable(self) -> bool:
        if self._locked:
            return False
        return self._can_edit is None or bool(self._can_edit())

    def set_locked(self, locked: bool) -> None:
        locked = bool(locked)
        if self._locked == locked:
            return
        self._locked = locked
        self.editableChanged.emit(self.is_editable())
        count = len(self._tasks())
        if count > 0:
            self.dataChanged.emit(self.index(0, 0), self.index(count - 1, 0))

    def set_running_id(self, task_id: str) -> None:
        if self._running_id == task_id:
            return
        old_id = self._running_id
        self._running_id = task_id
        for target_id in (old_id, task_id):
            row = self.row_of(target_id)
            if row >= 0:
                idx = self.index(row, 0)
                self.dataChanged.emit(idx, idx, [RUNNING_ROLE])

    def rowCount(self, parent: QModelIndex = QModelIndex()) -> int:
        if parent.isValid():
            return 0
        return len(self._tasks())

    def data(self, index: QModelIndex, role: int = int(Qt.ItemDataRole.DisplayRole)):
        if not index.isValid() or index.column() != 0:
            return None
        tasks = self._tasks()
        row = index.row()
        if not 0 <= row < len(tasks):
            return None
        task = tasks[row]
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole):
            return self._queue().title(task)
        if role == Qt.ItemDataRole.CheckStateRole:
            return Qt.CheckState.Checked if task.enabled else Qt.CheckState.Unchecked
        if role == ID_ROLE:
            return task.id
        if role == RUNNING_ROLE:
            return bool(self._running_id) and task.id == self._running_id
        return None

    def setData(self, index: QModelIndex, value, role: int = int(Qt.ItemDataRole.EditRole)) -> bool:
        if not self.is_editable() or not index.isValid() or index.column() != 0:
            return False
        tasks = self._tasks()
        row = index.row()
        if not 0 <= row < len(tasks):
            return False
        task = tasks[row]
        if role == Qt.ItemDataRole.CheckStateRole:
            checked = value in (Qt.CheckState.Checked, Qt.CheckState.Checked.value, True)
            if task.enabled == checked:
                return False
            task.enabled = checked
            self.dataChanged.emit(index, index, [Qt.ItemDataRole.CheckStateRole])
            self.changed.emit()
            return True
        if role == Qt.ItemDataRole.EditRole:
            if not self._queue().rename(task.id, str(value)):
                return False
            self.dataChanged.emit(index, index, [Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole])
            self.changed.emit()
            return True
        return False

    def flags(self, index: QModelIndex) -> Qt.ItemFlag:
        if not index.isValid():
            return Qt.ItemFlag.ItemIsDropEnabled if self.is_editable() else Qt.ItemFlag.NoItemFlags
        base = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if self.is_editable():
            base |= (
                Qt.ItemFlag.ItemIsUserCheckable
                | Qt.ItemFlag.ItemIsEditable
                | Qt.ItemFlag.ItemIsDragEnabled
            )
        return base

    def supportedDropActions(self) -> Qt.DropAction:
        return Qt.DropAction.MoveAction

    def mimeTypes(self) -> list[str]:
        return [TASK_ID_MIME]

    def mimeData(self, indexes: list[QModelIndex]) -> QMimeData:
        mime = QMimeData()
        for idx in indexes:
            if idx.isValid():
                task_id = self.data(idx, ID_ROLE)
                if task_id:
                    mime.setData(TASK_ID_MIME, QByteArray(str(task_id).encode("utf-8")))
                    break
        return mime

    def canDropMimeData(self, data: QMimeData, action: Qt.DropAction, row: int, column: int, parent: QModelIndex) -> bool:
        if not self.is_editable():
            return False
        if action != Qt.DropAction.MoveAction or parent.isValid():
            return False
        return data.hasFormat(TASK_ID_MIME)

    def dropMimeData(self, data: QMimeData, action: Qt.DropAction, row: int, column: int, parent: QModelIndex) -> bool:
        if not self.canDropMimeData(data, action, row, column, parent):
            return False
        task_id = bytes(data.data(TASK_ID_MIME)).decode("utf-8")
        src = self.row_of(task_id)
        if src < 0:
            return False
        tasks = self._tasks()
        dest = len(tasks) if row < 0 else min(row, len(tasks))
        if dest == src or dest == src + 1:
            return False
        if not self.beginMoveRows(QModelIndex(), src, src, QModelIndex(), dest):
            return False
        moved = tasks.pop(src)
        insert_at = dest - 1 if dest > src else dest
        tasks.insert(insert_at, moved)
        self.endMoveRows()
        self.changed.emit()
        self.taskMoved.emit(task_id)
        return True

    def row_of(self, task_id: str) -> int:
        if not task_id:
            return -1
        for row, task in enumerate(self._tasks()):
            if task.id == task_id:
                return row
        return -1

    def task_at(self, row: int) -> TaskBase | None:
        tasks = self._tasks()
        return tasks[row] if 0 <= row < len(tasks) else None

    def find_task(self, task_id: str) -> TaskBase | None:
        return self._queue().find(task_id)

    def add_task(self, task_type: str) -> TaskBase | None:
        if not self.is_editable():
            return None
        row = len(self._tasks())
        self.beginInsertRows(QModelIndex(), row, row)
        task = self._queue().add(task_type)
        self.endInsertRows()
        self.changed.emit()
        return task

    def duplicate_task(self, task_id: str) -> TaskBase | None:
        if not self.is_editable():
            return None
        src = self.row_of(task_id)
        if src < 0:
            return None
        self.beginInsertRows(QModelIndex(), src + 1, src + 1)
        clone = self._queue().duplicate(task_id)
        self.endInsertRows()
        self.changed.emit()
        return clone

    def remove_task(self, task_id: str) -> str | None:
        if not self.is_editable():
            return None
        row = self.row_of(task_id)
        if row < 0:
            return None
        self.beginRemoveRows(QModelIndex(), row, row)
        next_id = self._queue().remove(task_id)
        self.endRemoveRows()
        self.changed.emit()
        return next_id

    def move_task(self, task_id: str, offset: int) -> bool:
        if not self.is_editable():
            return False
        src = self.row_of(task_id)
        if src < 0:
            return False
        target = src + offset
        tasks = self._tasks()
        if not 0 <= target < len(tasks):
            return False
        dest = target + 1 if target > src else target
        if not self.beginMoveRows(QModelIndex(), src, src, QModelIndex(), dest):
            return False
        self._queue().move(task_id, offset)
        self.endMoveRows()
        self.changed.emit()
        self.taskMoved.emit(task_id)
        return True

    def toggle_task(self, task_id: str) -> bool:
        row = self.row_of(task_id)
        if row < 0:
            return False
        idx = self.index(row, 0)
        current = self.data(idx, Qt.ItemDataRole.CheckStateRole)
        new_state = Qt.CheckState.Unchecked if current == Qt.CheckState.Checked else Qt.CheckState.Checked
        return self.setData(idx, new_state, Qt.ItemDataRole.CheckStateRole)

    def set_all_enabled(self, enabled: bool) -> bool:
        if not self.is_editable():
            return False
        if not self._queue().set_all_enabled(enabled):
            return False
        count = len(self._tasks())
        if count > 0:
            self.dataChanged.emit(self.index(0, 0), self.index(count - 1, 0), [Qt.ItemDataRole.CheckStateRole])
        self.changed.emit()
        return True

    def refresh_titles(self) -> None:
        count = len(self._tasks())
        if count > 0:
            self.dataChanged.emit(
                self.index(0, 0),
                self.index(count - 1, 0),
                [Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.EditRole],
            )
