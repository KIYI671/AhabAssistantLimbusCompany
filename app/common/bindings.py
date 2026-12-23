from collections.abc import Callable
from typing import Any

from pydantic import ValidationError
from PySide6.QtCore import QObject, QSignalBlocker, SignalInstance
from PySide6.QtWidgets import QAbstractButton, QComboBox, QDoubleSpinBox, QLineEdit, QSpinBox, QWidget
from qfluentwidgets import ComboBox, SwitchButton

from app.common.value_store import ObservableStore, ValueStore
from module.logger import log


class FieldObserver(QObject):
    def __init__(self, parent: QObject, store: ValueStore, key: str, load: Callable[[], None]):
        super().__init__(parent)
        self._key = key
        self._load = load
        if isinstance(store, ObservableStore):
            store.rebound.connect(load)
            store.changed.connect(self._on_changed)

    def _on_changed(self, key: str) -> None:
        if key == self._key:
            self._load()


class Binding(QObject):
    """跟随控件一起销毁，让 Qt 自动断开 store 的信号连接。"""

    def __init__(
        self,
        widget: QWidget,
        store: ValueStore,
        key: str,
        *,
        edited: SignalInstance,
        read: Callable[[], Any],
        show: Callable[[Any], None],
    ):
        super().__init__(widget)
        self._widget = widget
        self._store = store
        self._key = key
        self._read = read
        self._show = show
        edited.connect(self._commit)
        FieldObserver(self, store, key, self.load)
        self.load()

    def load(self) -> None:
        value = self._store.get_value(self._key)
        with QSignalBlocker(self._widget):
            self._show(value)

    def _commit(self, *_: Any) -> None:
        value = self._read()
        try:
            self._store.set_value(self._key, value)
        except ValidationError:
            log.warning(f"配置项 {self._key!r} 校验失败，保留原值")
        # 写入可能被拒绝，也可能被校验器修正，两种情况都要读回。
        self.load()


def _bind_checkable(
    widget: QAbstractButton | SwitchButton, store: ValueStore, key: str, edited: SignalInstance
) -> Binding:
    return Binding(
        widget, store, key, edited=edited, read=widget.isChecked, show=lambda value: widget.setChecked(bool(value))
    )


def bind_checkbox(box: QAbstractButton, store: ValueStore, key: str) -> Binding:
    return _bind_checkable(box, store, key, box.toggled)


def bind_switch(switch: SwitchButton, store: ValueStore, key: str) -> Binding:
    return _bind_checkable(switch, store, key, switch.checkedChanged)


def bind_combobox(combo: ComboBox | QComboBox, store: ValueStore, key: str) -> Binding:
    """只在用户选择时写回 userData，重填选项后调用 load() 恢复选择。"""

    def show(value: Any) -> None:
        combo.setCurrentIndex(combo.findData(value))

    return Binding(combo, store, key, edited=combo.activated, read=combo.currentData, show=show)


def show_spin_value(spin: QSpinBox | QDoubleSpinBox, value: int | float | None) -> None:
    if value is None:
        value = spin.minimum()
    # 值没变也调 setValue 会把正在输入的 "0.1" 重排成 "0.10"，后面再敲的数字会超出小数位被拒收
    if isinstance(spin, QSpinBox):
        target = int(value)
        if spin.value() != target:
            spin.setValue(target)
    elif spin.value() != value:
        spin.setValue(value)


def bind_spinbox(spin: QSpinBox | QDoubleSpinBox, store: ValueStore, key: str) -> Binding:
    return Binding(
        spin, store, key, edited=spin.valueChanged, read=spin.value, show=lambda value: show_spin_value(spin, value)
    )


def bind_line_edit(edit: QLineEdit, store: ValueStore, key: str) -> Binding:
    def show(value: Any) -> None:
        edit.setText("" if value is None else str(value))

    return Binding(edit, store, key, edited=edit.editingFinished, read=edit.text, show=show)
