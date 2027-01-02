import time
from unittest.mock import Mock

import pytest

from module.my_error.my_error import cannotOperateGameError
from tasks.base import make_enkephalin_module as enkephalin
from tasks.base import script_task_scheme as scheme
from tasks.base.task_hooks import TaskHooks
from tasks.tools import enkephalin_assembly as assembly


@pytest.fixture
def stalled_panel(monkeypatch):
    now = 100.0
    auto = Mock()
    auto.take_screenshot.side_effect = [object()] * 3
    auto.get_restore_time.return_value = None
    auto.find_element.return_value = False

    def click(target, **kwargs):
        nonlocal now
        if target != "home/enkephalin_box_assets.png":
            return target.startswith("enkephalin/")
        assert now == 100.0, "超时后仍在尝试打开换饼面板"
        now += 61
        return True

    auto.click_element.side_effect = click
    monkeypatch.setattr(time, "time", lambda: now)
    monkeypatch.setattr(enkephalin, "auto", auto)
    monkeypatch.setattr(enkephalin, "cfg", Mock(skip_enkephalin=False))
    monkeypatch.setattr(enkephalin, "sleep", lambda _: None)
    monkeypatch.setattr(enkephalin, "get_task_hooks", TaskHooks)
    return auto


@pytest.mark.parametrize("callback", ["explicit", "default", "none"])
def test_stall_stops_before_next_screenshot(monkeypatch, stalled_panel, callback):
    default = None if callback == "none" else Mock()
    explicit = Mock() if callback == "explicit" else None
    monkeypatch.setattr(enkephalin, "get_task_hooks", lambda: TaskHooks(on_enkephalin_stall=default))

    with pytest.raises(cannotOperateGameError, match="体力换饼") as error:
        enkephalin.make_enkephalin_module(on_stall=explicit)

    stalled_panel.take_screenshot.assert_called_once()
    if explicit:
        explicit.assert_called_once_with(str(error.value))
        default.assert_not_called()
    elif default:
        default.assert_called_once_with(str(error.value))


def test_lunacy_exchange_stops_when_panel_times_out(stalled_panel):
    with pytest.raises(cannotOperateGameError, match="狂气换体"):
        enkephalin.lunacy_to_enkephalin(times=1)
    targets = [call.args[0] for call in stalled_panel.click_element.call_args_list]
    assert "enkephalin/use_lunacy_assets.png" not in targets


def test_resume_resets_timeout_and_allows_conversion(monkeypatch, stalled_panel):
    auto = stalled_panel
    auto.get_restore_time.side_effect = lambda: 160.0 if auto.take_screenshot.called else None
    auto.find_element.side_effect = lambda target, **kwargs: (
        auto.take_screenshot.call_count == 2 and target == "enkephalin/all_in_assets.png"
    )
    monkeypatch.setattr(enkephalin, "retry", lambda: True)
    on_stall = Mock()

    assert enkephalin.make_enkephalin_module(on_stall=on_stall) is True
    on_stall.assert_not_called()


def test_mirror_does_not_swallow_stall_as_retryable_failure(monkeypatch, stalled_panel):
    monkeypatch.setattr(scheme, "cfg", Mock(auto_hard_mirror=False))
    monkeypatch.setattr(scheme, "Mirror", Mock())
    monkeypatch.setattr(scheme, "back_init_menu", Mock())

    with pytest.raises(cannotOperateGameError, match="体力换饼"):
        scheme.onetime_mir_process(Mock(), 1)


def test_production_runner_reports_stall_and_exits(monkeypatch, stalled_panel):
    runner = assembly.ProductionRunner()
    monkeypatch.setattr(scheme, "init_game", Mock())
    monkeypatch.setattr(runner, "_set_win", Mock())
    monkeypatch.setattr(runner, "_back_init_menu_with_tool_policy", Mock(return_value=True))
    monkeypatch.setattr(assembly, "path_manager", Mock())
    monkeypatch.setattr(assembly, "auto", Mock())
    on_error = Mock()

    runner.run(on_error=on_error)

    on_error.assert_called_once()
    assert "体力换饼" in on_error.call_args.args[0]
    assembly.auto.find_element.assert_not_called()
