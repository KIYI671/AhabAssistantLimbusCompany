from __future__ import annotations

import os
from typing import Any

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest  # noqa: E402
import shiboken6  # noqa: E402
from qfluentwidgets import SwitchButton  # noqa: E402


def test_hdr_warning_switch_saves_to_config_and_keeps_chinese_labels(qapp, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.setting_interface import SettingInterface
    from module.config import cfg

    values = {"experimental_hdr_warning": True}
    written: list[tuple[str, Any]] = []
    real_get = cfg.get_value
    monkeypatch.setattr(cfg, "get_value", lambda k, d=None: values[k] if k in values else real_get(k, d))

    def fake_set(k: str, v: Any) -> bool:
        written.append((k, v))
        values[k] = v
        return True

    monkeypatch.setattr(cfg, "set_value", fake_set)

    page = SettingInterface()
    switch = page.hdr_warning_card.findChild(SwitchButton)
    assert switch is not None
    assert switch.isChecked() is True
    assert switch.getText() == "开"
    assert page.hdr_warning_card.height() == page.keep_screen_awake_card.height()

    switch.setChecked(False)
    assert ("experimental_hdr_warning", False) in written
    assert switch.getText() == "关"

    page.retranslateUi()
    assert switch.getText() == "关"


def test_opening_saved_team_restores_linked_controls(qapp, monkeypatch, fail_on_qt_slot_errors) -> None:
    from app.language_manager import LanguageManager
    from app.team_setting_card import BaseCheckBox, BaseComboBox, SinnerSelect, TeamSettingCard, all_sinners_name
    from module.config import cfg
    from module.config.config_typing import TeamSetting

    saved = TeamSetting(defense_for_solo=True, defense_for_solo_turns=3)
    saved.chosen_sinners[0] = 1
    saved.sinner_order[0] = 1
    saved.sinners_be_select = 1
    monkeypatch.setitem(cfg.config.teams, "1", saved)
    monkeypatch.setattr(LanguageManager(), "translatable_components", [])

    card = TeamSettingCard(1)
    try:
        defense = card.findChild(BaseCheckBox, "defense_for_solo")
        turns = card.findChild(BaseComboBox, "defense_for_solo_turns").combo_box
        sinner = card.findChild(SinnerSelect, all_sinners_name[0])
        assert defense.check_box.isChecked()
        assert turns.isEnabled()
        assert turns.currentText() == "3"
        assert sinner.mask_widget.property("checked") == "true"

        defense.check_box.click()
        assert not turns.isEnabled()
        assert card.team_setting.defense_for_solo is False
        assert saved.defense_for_solo is True
    finally:
        shiboken6.delete(card)


def test_bound_double_spinbox_keeps_decimal_keystrokes_and_reverts_when_read_only(qapp, fail_on_qt_slot_errors) -> None:
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from qfluentwidgets import DoubleSpinBox

    from app.common.bindings import bind_spinbox
    from app.common.value_store import ModelStore
    from module.config import cfg

    draft = cfg.config.model_copy(deep=True)
    draft.screenshot_interval = 0.1
    store = ModelStore()
    store.bind(draft)

    spin = DoubleSpinBox()
    spin.setDecimals(2)
    spin.setMinimum(0.01)
    bind_spinbox(spin, store, "screenshot_interval")
    try:
        line_edit = spin.lineEdit()
        line_edit.selectAll()
        QTest.keyClick(line_edit, Qt.Key.Key_Backspace)
        for ch in "0.45":
            QTest.keyClicks(line_edit, ch)
        assert spin.value() == pytest.approx(0.45)
        assert draft.screenshot_interval == pytest.approx(0.45)

        assert store.set_value("screenshot_interval", 0.6) is True
        assert spin.value() == pytest.approx(0.6)

        store.set_read_only(True)
        spin.setValue(0.8)
        assert spin.value() == pytest.approx(0.6)
        assert draft.screenshot_interval == pytest.approx(0.6)
    finally:
        shiboken6.delete(spin)
