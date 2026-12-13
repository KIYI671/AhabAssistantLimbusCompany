from PySide6.QtCore import QEvent, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (
    CheckBox,
    FluentIcon,
    ScrollArea,
    ToggleToolButton,
    ToolTipFilter,
    TransparentToolButton,
    themeColor,
)


class TaskRow(QWidget):
    def __init__(self, task_id: str, enabled: bool, parent: QWidget):
        super().__init__(parent)
        self.task_id = task_id
        self.handle = TransparentToolButton(FluentIcon.MENU, self)
        self.handle.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.handle.setCursor(Qt.CursorShape.OpenHandCursor)
        self.check_box = CheckBox(self)
        self.check_box.setChecked(enabled)
        self.settings = ToggleToolButton(FluentIcon.SETTING, self)
        self.remove = TransparentToolButton(FluentIcon.DELETE, self)
        for button in (self.handle, self.remove):
            button.setFixedSize(26, 30)
            button.installEventFilter(ToolTipFilter(button))
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 4, 10, 4)
        layout.setSpacing(3)
        layout.addWidget(self.handle)
        layout.addWidget(self.check_box, 1)
        layout.addWidget(self.settings)
        layout.addWidget(self.remove)


class DraggableTaskList(QWidget):
    """仅手柄响应排序操作。行的身份与显示位置、翻译文本无关。"""

    order_changed = Signal(list)
    remove_requested = Signal(str)

    def __init__(self, scroll: ScrollArea, parent=None):
        super().__init__(parent)
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(4)
        self._layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self._scroll = scroll
        self._timer = QTimer(self, interval=40)
        self._timer.timeout.connect(self._scroll_at_edge)
        self.rows: dict[str, TaskRow] = {}
        self._pressed: TransparentToolButton | None = None
        self._origin = QPoint()
        self._dragging = False
        self._indicator = QFrame(self)
        self._indicator.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self._indicator.hide()

    def add_task(self, task_id: str, title: str, enabled: bool) -> TaskRow:
        row = TaskRow(task_id, enabled, self)
        self.rows[task_id] = row
        self._layout.addWidget(row)
        row.handle.installEventFilter(self)
        row.remove.clicked.connect(lambda: self.remove_requested.emit(task_id))
        self.set_title(task_id, title)
        return row

    def remove_task(self, task_id: str):
        row = self.rows.pop(task_id)
        if row.handle is self._pressed:
            self._cancel()
        row.handle.removeEventFilter(self)
        self._layout.removeWidget(row)
        row.hide()
        row.deleteLater()

    def set_title(self, task_id: str, title: str):
        row = self.rows[task_id]
        row.check_box.setText(title)
        row.check_box.setToolTip(title)
        row.settings.setAccessibleName(title)
        row.handle.setAccessibleName(self.tr("调整顺序：{0}").format(title))
        row.handle.setToolTip(self.tr("拖动或按 ↑ / ↓ 调整执行顺序，按 Esc 取消拖动"))
        row.remove.setToolTip(self.tr("删除任务：{0}").format(title))
        row.remove.setAccessibleName(row.remove.toolTip())

    def _scroll_at_edge(self):
        viewport = self._scroll.viewport()
        pos = viewport.mapFromGlobal(QCursor.pos())
        if viewport.rect().contains(pos):
            bar = self._scroll.verticalScrollBar()
            if pos.y() < 20 or pos.y() >= viewport.height() - 20:
                bar.setValue(bar.value() + (-10 if pos.y() < 20 else 10))
                self._drop_target(self.mapFromGlobal(QCursor.pos()))

    def _row(self, index: int) -> TaskRow:
        return self._layout.itemAt(index).widget()

    def _move(self, row: TaskRow, target: int):
        if not 0 <= target < self._layout.count() or target == self._layout.indexOf(row):
            return
        self._layout.removeWidget(row)
        self._layout.insertWidget(target, row)
        self.order_changed.emit([self._row(i).task_id for i in range(self._layout.count())])

    def _drop_target(self, pos: QPoint) -> int | None:
        viewport = self._scroll.viewport()
        if not self.rect().contains(pos) or not viewport.rect().contains(self.mapTo(viewport, pos)):
            self._indicator.hide()
            return None
        # 先找插入间隙，再扣除原行，得到移动后的行号。
        count = self._layout.count()
        gap = next((i for i in range(count) if pos.y() < self._row(i).geometry().center().y()), count)
        source = self._layout.indexOf(self._pressed.parentWidget())
        target = gap - 1 if gap > source else gap
        if target == source:
            self._indicator.hide()
            return None

        top = self._row(gap - 1).geometry().bottom() if gap else 0
        bottom = self._row(gap).geometry().top() if gap < count else top + 2
        y = max(0, min((top + bottom) // 2 - 1, self.height() - 2))
        self._indicator.setGeometry(0, y, self.width(), 2)
        self._indicator.raise_()
        self._indicator.show()
        return target

    def _cancel(self):
        self._timer.stop()
        self._indicator.hide()
        self._pressed.setCursor(Qt.CursorShape.OpenHandCursor)
        self._pressed = None
        self._dragging = False

    def eventFilter(self, handle, event):
        # Qt 会把按下后的移动和释放继续发给手柄，无需手动抓取鼠标。
        kind = event.type()
        if not handle.isEnabled() and self._pressed is None:
            return False
        if kind == QEvent.Type.MouseButtonPress and event.button() == Qt.MouseButton.LeftButton:
            self._pressed = handle
            self._origin = event.position().toPoint()
            handle.setFocus(Qt.FocusReason.MouseFocusReason)
            return True
        if kind == QEvent.Type.KeyPress and self._pressed is None and event.key() in (Qt.Key.Key_Up, Qt.Key.Key_Down):
            row = handle.parentWidget()
            step = -1 if event.key() == Qt.Key.Key_Up else 1
            self._move(row, self._layout.indexOf(row) + step)
            self._layout.activate()
            self._scroll.ensureWidgetVisible(row, 0, 4)
            return True
        if handle is not self._pressed:
            return False
        if kind == QEvent.Type.MouseMove:
            point = event.position().toPoint()
            if not self._dragging and (point - self._origin).manhattanLength() >= QApplication.startDragDistance():
                self._dragging = True
                self._timer.start()
                handle.setCursor(Qt.CursorShape.ClosedHandCursor)
                self._indicator.setStyleSheet(f"background-color: {themeColor().name()}")
            if self._dragging:
                self._drop_target(handle.mapTo(self, point))
            return True
        if kind == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
            target = self._drop_target(handle.mapTo(self, event.position().toPoint())) if self._dragging else None
            self._cancel()
            if target is not None:
                self._move(handle.parentWidget(), target)
            return True
        if kind == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            self._cancel()
            return True
        if kind in (
            QEvent.Type.FocusOut,
            QEvent.Type.Hide,
            QEvent.Type.EnabledChange,
            QEvent.Type.WindowDeactivate,
            QEvent.Type.UngrabMouse,
        ):
            self._cancel()
        return False
