from __future__ import annotations

import gc
import os
from typing import Any

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
import shiboken6  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402
from PySide6.QtWidgets import QComboBox, QWidget  # noqa: E402
from qfluentwidgets import CheckBox, ComboBox, LineEdit, SwitchButton  # noqa: E402

from app.common.bindings import (  # noqa: E402
    bind_checkbox,
    bind_combobox,
    bind_line_edit,
)
from app.common.value_store import ModelStore, ValueStore  # noqa: E402


class _Sample(BaseModel):
    enabled: bool = False
    team: int = 1
    count: int = Field(default=1, ge=0, le=5)
    note: str | None = None


class _PlainStore:
    def __init__(self, **values: Any) -> None:
        self.values: dict[str, Any] = dict(values)

    def get_value(self, key: str, default: Any = None) -> Any:
        return self.values.get(key, default)

    def set_value(self, key: str, value: Any) -> None:
        self.values[key] = value


@pytest.fixture
def store(qapp) -> ModelStore:
    model_store = ModelStore()
    model_store.bind(_Sample())
    return model_store


def _user_select(combo: ComboBox | QComboBox, index: int) -> None:
    combo.setCurrentIndex(index)
    combo.activated.emit(index)


def test_model_store_signals_and_write_guards(qapp) -> None:
    allowed = True
    model_store = ModelStore(can_edit=lambda: allowed)
    changed_keys: list[str] = []
    rebound_count = 0
    read_only_events: list[bool] = []

    def on_rebound() -> None:
        nonlocal rebound_count
        rebound_count += 1

    model_store.changed.connect(changed_keys.append)
    model_store.rebound.connect(on_rebound)
    model_store.readOnlyChanged.connect(read_only_events.append)

    assert model_store.get_value("count", 9) == 9
    assert model_store.set_value("count", 2) is False

    model = _Sample()
    model_store.bind(model)
    assert rebound_count == 1

    assert model_store.set_value("count", 3) is True
    assert model_store.set_value("count", 3) is True
    assert changed_keys == ["count"]

    # Pydantic 校验失败被拦截返回 False；路径拼错仍抛 AttributeError
    assert model_store.set_value("count", 99) is False
    assert model.count == 3
    with pytest.raises(AttributeError):
        model_store.set_value("unknown_key", 1)

    model_store.set_read_only(True)
    model_store.set_read_only(True)
    assert read_only_events == [True]
    assert model_store.set_value("count", 4) is False

    model_store.set_read_only(False)
    allowed = False
    assert model_store.is_read_only is True
    assert model_store.set_value("count", 4) is False


def test_binding_sync_rebound_bounce_and_plain_store(store: ModelStore) -> None:
    box = CheckBox()
    bind_checkbox(box, store, "enabled")

    seen: list[str] = []
    store.changed.connect(seen.append)

    box.setChecked(True)
    assert store.model.enabled is True
    assert seen == ["enabled"]

    # rebound 刷新不应触发二次写回
    seen.clear()
    store.bind(_Sample(enabled=False))
    assert box.isChecked() is False
    assert seen == []

    # 只读拒绝时控件回弹自身
    store.set_read_only(True)
    box.setChecked(True)
    assert box.isChecked() is False

    # 无信号 ValueStore（如 cfg）只做初始加载与写回
    plain: ValueStore = _PlainStore(enabled=True)
    plain_box = CheckBox()
    bind_checkbox(plain_box, plain, "enabled")
    assert plain_box.isChecked() is True
    plain_box.setChecked(False)
    assert plain.values["enabled"] is False


def test_combobox_writes_only_on_user_selection(store: ModelStore) -> None:
    combo = ComboBox()
    store.model.team = 2
    binding = bind_combobox(combo, store, "team")

    # 绑定后填充选项、代码改下标或清空，都不应改写 store
    combo.addItem("one", userData=1)
    combo.addItem("two", userData=2)
    combo.addItem("three", userData=3)
    assert store.model.team == 2

    binding.load()
    assert combo.currentIndex() == 1

    combo.setCurrentIndex(2)
    assert store.model.team == 2

    _user_select(combo, 2)
    assert store.model.team == 3

    native = QComboBox()
    native.addItem("one", 1)
    native.addItem("two", 2)
    store.model.team = 2
    bind_combobox(native, store, "team")
    native.clear()
    assert store.model.team == 2


def test_line_edit_commits_only_on_editing_finished(store: ModelStore) -> None:
    edit = LineEdit()
    bind_line_edit(edit, store, "note")
    assert edit.text() == ""

    edit.setText("draft")
    assert store.model.note is None
    edit.editingFinished.emit()
    assert store.model.note == "draft"


def test_binding_disconnects_on_widget_destruction(store: ModelStore, fail_on_qt_slot_errors) -> None:
    survivor = CheckBox()
    bind_checkbox(survivor, store, "enabled")
    gc.collect()

    parent = QWidget()
    box = CheckBox(parent)
    bind_checkbox(box, store, "enabled")

    shiboken6.delete(parent)
    assert not shiboken6.isValid(box)

    store.bind(_Sample(enabled=True))
    store.changed.emit("enabled")
    assert survivor.isChecked() is True


def test_hdr_warning_card_writes_cfg_and_keeps_chinese_labels(qapp, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.setting_interface import SettingInterface
    from module.config import cfg

    values = {"experimental_hdr_warning": True}
    written: list[tuple[str, Any]] = []
    real_get = cfg.get_value
    monkeypatch.setattr(cfg, "get_value", lambda k, d=None: values[k] if k in values else real_get(k, d))
    monkeypatch.setattr(cfg, "set_value", lambda k, v: written.append((k, v)))

    page = SettingInterface()
    switch = page.hdr_warning_card.findChild(SwitchButton)
    assert switch is not None
    assert switch.isChecked() is True
    assert switch.getText() == "开"

    switch.setChecked(False)
    assert ("experimental_hdr_warning", False) in written
    assert switch.getText() == "关"

    page.retranslateUi()
    assert switch.getText() == "关"
