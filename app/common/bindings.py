from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QSignalBlocker, SignalInstance
from PySide6.QtWidgets import QAbstractButton, QComboBox, QDoubleSpinBox, QLineEdit, QSpinBox, QWidget
from qfluentwidgets import ComboBox, SwitchButton

from app.common.value_store import ValueStore

_MISSING = object()


class Binding(QObject):
    """让一个 widget 和 store 里的一个 key 双向同步。

    Binding 是 widget 的 child object， widget 销毁时它也跟着销毁，连到它的信号随之断开，store 在 widget 销毁后再发 rebound / changed 不会碰到已删除的 C++ 对象。

    store 有 rebound / changed 信号就跟随刷新； cfg 这样没有信号的 store 只做 initial loading 和 writeback。
    writeback 时 set_value 返回 False（read-only 或 validation failure）就把 widget revert 到 store 里的值。
    """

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
        rebound = getattr(store, "rebound", None)
        if rebound is not None:
            rebound.connect(self.load)
        changed = getattr(store, "changed", None)
        if changed is not None:
            changed.connect(self._on_changed)
        self.load()

    def load(self) -> None:
        value = self._store.get_value(self._key, _MISSING)
        if value is _MISSING:
            return
        with QSignalBlocker(self._widget):
            self._show(value)

    def _commit(self, *_: Any) -> None:
        if self._store.set_value(self._key, self._read()) is False:
            self.load()

    def _on_changed(self, key: str) -> None:
        if key == self._key:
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
    """选项的值放在 userData 里（addItem(text, userData=value)），显示文字可以随语言切换。

    只在用户选择时（activated）写回：代码里加选项、清空、setCurrentIndex 都不会改 store。
    绑定之后再加或重填选项，调用返回值的 load() 让下拉框选中 store 里的值。
    """

    def show(value: Any) -> None:
        index = combo.findData(value)
        if index >= 0:
            combo.setCurrentIndex(index)

    return Binding(combo, store, key, edited=combo.activated, read=combo.currentData, show=show)


def bind_spinbox(spin: QSpinBox | QDoubleSpinBox, store: ValueStore, key: str) -> Binding:
    def show(value: Any) -> None:
        if value is not None:
            spin.setValue(value)

    return Binding(spin, store, key, edited=spin.valueChanged, read=spin.value, show=show)


def bind_line_edit(edit: QLineEdit, store: ValueStore, key: str) -> Binding:
    """编辑结束（回车或失去焦点）才写回，避免每敲一个字就写一次配置。"""
    return Binding(
        edit,
        store,
        key,
        edited=edit.editingFinished,
        read=edit.text,
        show=lambda value: edit.setText("" if value is None else str(value)),
    )
