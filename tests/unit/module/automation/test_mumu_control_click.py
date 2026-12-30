from __future__ import annotations

from unittest.mock import MagicMock

from module.automation.input_handlers.simulator import mumu_control
from module.automation.input_handlers.simulator.mumu_control import MumuControl


def test_mumu_click_respects_mouse_down_duration_and_bounds(monkeypatch) -> None:
    """MuMu 点击按下时长应遵循 cfg.mouse_down_duration，并钳制在 [0.05, 0.5] 秒内。"""
    ctrl = object.__new__(MumuControl)
    ctrl.down = MagicMock()
    ctrl.up = MagicMock()

    sleeps: list[float] = []
    monkeypatch.setattr(mumu_control.time, "sleep", lambda sec: sleeps.append(sec))

    monkeypatch.setattr(mumu_control.cfg, "mouse_down_duration", 0.1)
    ctrl.click(100, 200)
    assert sleeps == [0.1, 0.035]
    ctrl.down.assert_called_with(100, 200)
    ctrl.up.assert_called_once()

    sleeps.clear()
    monkeypatch.setattr(mumu_control.cfg, "mouse_down_duration", 0.01)
    ctrl.click(100, 200)
    assert sleeps == [0.05, 0.035]

    sleeps.clear()
    monkeypatch.setattr(mumu_control.cfg, "mouse_down_duration", 2.0)
    ctrl.click(100, 200)
    assert sleeps == [0.5, 0.035]

    sleeps.clear()
    monkeypatch.setattr(mumu_control.cfg, "mouse_down_duration", "invalid")
    ctrl.click(100, 200)
    assert sleeps == [0.05, 0.035]
