import runpy
import sys
from pathlib import Path
from unittest.mock import Mock

import pytest


@pytest.fixture
def settlement(monkeypatch):
    # 隔离游戏输入、配置和 OCR 引擎，直接验证结算时的动作和计数。
    for name in (
        "win32gui",
        "module.automation",
        "module.config",
        "module.game_and_screen",
        "module.logger",
        "module.ocr",
        "tasks.base.retry",
        "utils.image_utils",
        "utils.path_manager",
    ):
        monkeypatch.setitem(sys.modules, name, Mock())
    script = Path(__file__).resolve().parents[1] / "tasks/tools/schemacraft.py"
    runner = runpy.run_path(str(script))["SchemacraftRunner"]()
    runner.settlement_confirmed = True
    frame = Mock()
    frame.find.return_value = None
    frame.blue_fraction.return_value = 0.16
    frame.bottom_right_button_ready.return_value = True
    return runner, frame


def test_wrapped_english_results_count_once(settlement):
    runner, frame = settlement
    text = {(40, 32, 310, 155): "Final Battle\nResults", (442, 82, 880, 122): "Pass EXP +12"}
    frame.read_text.side_effect = lambda box: text.get(box, "")
    for _ in range(2):
        assert runner.next_action(frame) == ("本局获得 12 点通行证经验", (2235, 1320))
    assert runner.completed_rounds == 1


def test_original_results_template_skips_title_ocr(settlement):
    runner, frame = settlement
    frame.find.side_effect = lambda name, **kwargs: name == "final_battle_results_assets"
    frame.read_text.side_effect = lambda box: "+28" if box == (442, 82, 880, 122) else ""
    assert runner.next_action(frame) == ("本局获得 28 点通行证经验", (2235, 1320))
    frame.blue_fraction.assert_not_called()


@pytest.mark.parametrize("title, exp, ready", [(0, 0.16, True), (0.16, 0, True), (0.16, 0.16, False)])
def test_incomplete_results_skip_ocr(settlement, title, exp, ready):
    runner, frame = settlement
    frame.blue_fraction.side_effect = [title, exp]
    frame.bottom_right_button_ready.return_value = ready
    assert runner.next_action(frame) is None
    frame.read_text.assert_not_called()


@pytest.mark.parametrize("title, exp", [("Battle Report", "Pass EXP +12"), ("Final Battle Results", "")])
def test_results_require_title_and_exp(settlement, title, exp):
    runner, frame = settlement
    frame.read_text.side_effect = lambda box: title if box == (40, 32, 310, 155) else exp
    assert runner.next_action(frame) is None
    assert runner.completed_rounds == 0
