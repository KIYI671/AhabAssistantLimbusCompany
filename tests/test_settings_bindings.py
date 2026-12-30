from contextlib import contextmanager

import pytest
import shiboken6
from PySide6.QtCore import Qt
from PySide6.QtTest import QTest

from module.config import cfg
from module.config.config_typing import TeamSetting

pytestmark = pytest.mark.filterwarnings("error::pytest.PytestUnraisableExceptionWarning")


@pytest.fixture(autouse=True)
def check_qt_slots(qapp, capsys):
    yield
    # 信号触发的回调抛出异常时，PySide6 会把异常写到 stderr，不会传回信号发送方。
    stderr = capsys.readouterr().err
    assert "Traceback (most recent call last)" not in stderr, stderr


@pytest.fixture(autouse=True)
def restore_config():
    cfg.flush()
    original = cfg.config_path.read_bytes()
    yield
    cfg.flush()
    cfg.config_path.write_bytes(original)
    cfg.just_load_config()


@contextmanager
def settings_widget(widget):
    from app.language_manager import LanguageManager

    try:
        yield widget
    finally:
        manager = LanguageManager()
        for component, _ in manager.translatable_components.copy():
            if component is widget or widget.isAncestorOf(component):
                manager.unregister_component(component)
        shiboken6.delete(widget)


def test_hdr_warning_switch_saves_to_config_and_keeps_chinese_labels() -> None:
    from app.setting_interface import SettingInterface

    cfg.set_value("experimental_hdr_warning", True)
    cfg.flush()
    with settings_widget(SettingInterface()) as page:
        switch = page.hdr_warning_switch
        assert switch.isChecked() is True
        assert switch.getText() == "开"

        QTest.mouseClick(switch.indicator, Qt.MouseButton.LeftButton)
        assert switch.getText() == "关"
        page.retranslateUi()
        assert switch.getText() == "关"

        cfg.flush()
        cfg.just_load_config()
        assert cfg.config.experimental_hdr_warning is False


def test_saved_team_restores_selection_and_keeps_edits_local_until_save() -> None:
    from app.team_setting_card import TeamSettingCard

    saved = TeamSetting(defense_for_solo=True, defense_for_solo_turns=3)
    saved.chosen_sinners[0] = 1
    saved.sinner_order[0] = 1
    saved.sinners_be_select = 1
    cfg.set_value("1", saved, config_obj=cfg.config.teams)
    cfg.flush()
    cfg.just_load_config()

    with settings_widget(TeamSettingCard(1)) as card:
        settings = card.customize_settings_module
        defense = settings.defense_for_solo.check_box
        turns = settings.defense_for_solo_turns.combo_box
        assert defense.isChecked()
        assert turns.isEnabled()
        assert turns.currentText() == "3"

        QTest.mouseClick(card.sinner_selects["YiSang"], Qt.MouseButton.LeftButton)
        defense.click()
        assert not turns.isEnabled()
        assert card.team_setting.defense_for_solo is False
        assert card.team_setting.sinners_be_select == 0
        assert cfg.config.teams["1"].chosen_sinners[0] == 1
        assert cfg.config.teams["1"].defense_for_solo is True

        card.confirm_button.click()
        cfg.flush()
        cfg.just_load_config()
        team = cfg.config.teams["1"]
        assert team.chosen_sinners[0] == 0
        assert team.defense_for_solo is False


def test_bound_double_spinbox_keeps_decimal_keystrokes_and_reverts_when_read_only() -> None:
    from qfluentwidgets import DoubleSpinBox

    from app.common.bindings import bind_spinbox
    from app.common.value_store import ModelStore

    draft = cfg.config.model_copy(deep=True)
    draft.screenshot_interval = 0.1
    store = ModelStore()
    store.bind(draft)

    with settings_widget(DoubleSpinBox()) as spin:
        spin.setDecimals(2)
        spin.setMinimum(0.01)
        bind_spinbox(spin, store, "screenshot_interval")
        line_edit = spin.lineEdit()
        line_edit.selectAll()
        QTest.keyClick(line_edit, Qt.Key.Key_Backspace)
        QTest.keyClicks(line_edit, "0")
        line_edit.insert(spin.locale().decimalPoint())
        QTest.keyClicks(line_edit, "45")
        assert spin.value() == pytest.approx(0.45)
        assert draft.screenshot_interval == pytest.approx(0.45)

        assert store.set_value("screenshot_interval", 0.6) is True
        assert spin.value() == pytest.approx(0.6)

        store.set_read_only(True)
        spin.setValue(0.8)
        assert spin.value() == pytest.approx(0.6)
        assert draft.screenshot_interval == pytest.approx(0.6)
