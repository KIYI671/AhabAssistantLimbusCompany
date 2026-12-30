import importlib
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

mod = importlib.import_module("tasks.battle.battle")


@pytest.mark.parametrize(
    ("simulator", "expected_interval"),
    [
        (False, 0.5 / 1.5),
        (True, 0.5),
    ],
)
def test_defense_this_round_sleep_interval(monkeypatch, simulator, expected_interval):
    sleeps = []
    monkeypatch.setattr(mod, "sleep", lambda seconds: sleeps.append(seconds))
    monkeypatch.setattr(
        mod,
        "cfg",
        SimpleNamespace(set_win_size=1080, mouse_action_interval=0.5, simulator=simulator),
    )

    auto = MagicMock()
    auto.find_element.side_effect = lambda target, **kwargs: {
        "battle/gear_left.png": (100, 800),
        "battle/gear_right.png": (600, 800),
    }.get(target)
    monkeypatch.setattr(mod, "auto", auto)

    assert mod.Battle._defense_this_round() is True
    assert len(sleeps) >= 2
    assert sleeps[0] == pytest.approx(expected_interval)
    assert all(s == pytest.approx(expected_interval) for s in sleeps[:-1])
