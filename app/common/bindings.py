from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QSignalBlocker, SignalInstance
from PySide6.QtWidgets import QAbstractButton, QComboBox, QDoubleSpinBox, QLineEdit, QSpinBox, QWidget
from qfluentwidgets import ComboBox, SwitchButton

from app.common.value_store import ObservableStore, ValueStore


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
    """让一个 widget 和 store 里的一个 key 双向同步。

    Binding 是 widget 的 child object， widget 销毁时它也跟着销毁，连到它的信号随之断开，store 在 widget 销毁后再发 rebound / changed 不会碰到已删除的 C++ 对象。

    store 实现 ObservableStore 就跟随 rebound / changed 刷新；纯 ValueStore（如 cfg）只做初始化加载与写回。
    写回后无条件重新读取，写入被拒时自动恢复原值，校验器修正输入时同步显示修正后的值。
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
        FieldObserver(self, store, key, self.load)
        self.load()

    def load(self) -> None:
        value = self._store.get_value(self._key)
        with QSignalBlocker(self._widget):
            self._show(value)

    def _commit(self, *_: Any) -> None:
        self._store.set_value(self._key, self._read())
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
        combo.setCurrentIndex(combo.findData(value))

    return Binding(combo, store, key, edited=combo.activated, read=combo.currentData, show=show)


def show_spin_value(spin: QSpinBox | QDoubleSpinBox, value: int | float | None) -> None:
    if value is None:
        target = spin.minimum()
    elif isinstance(spin, QSpinBox):
        target = int(value)
    else:
        target = value
    # 值没变也调 setValue 会把正在输入的 "0.1" 重排成 "0.10"，后面再敲的数字会超出小数位被拒收
    if spin.value() != target:
        spin.setValue(target)


def bind_spinbox(spin: QSpinBox | QDoubleSpinBox, store: ValueStore, key: str) -> Binding:
    return Binding(
        spin, store, key, edited=spin.valueChanged, read=spin.value, show=lambda value: show_spin_value(spin, value)
    )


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
