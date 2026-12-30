from types import SimpleNamespace
from unittest.mock import MagicMock

from tasks.mirror import mirror as mod


def _make_mirror(opening_bonus):
    m = mod.Mirror.__new__(mod.Mirror)
    m.use_starlight = False
    m.opening_bonus = opening_bonus
    return m


def test_enter_mir_with_star_returns_false_when_coins_missing(monkeypatch):
    auto = MagicMock()
    auto.find_element.return_value = None
    monkeypatch.setattr(mod, "auto", auto)

    mirror = _make_mirror([1] * 10)
    assert mirror.enter_mir_with_star() is False


def test_enter_mir_with_star_selects_individual_bonuses_once(monkeypatch):
    monkeypatch.setattr(mod, "sleep", lambda _: None)
    monkeypatch.setattr(mod, "retry", lambda: True)
    monkeypatch.setattr(mod, "cfg", SimpleNamespace(set_win_size=1440))

    frame = {"n": 0, "enter_thresholds": []}
    auto = MagicMock()
    auto.take_screenshot.return_value = object()
    auto.find_element.side_effect = lambda target, **kwargs: (
        (2000, 100) if target == "mirror/road_to_mir/dreaming_star/coins_assets.png" else None
    )

    def click_element(target, **kwargs):
        if target == "mirror/road_to_mir/dreaming_star/dreaming_star_enter_assets.png":
            frame["n"] += 1
            frame["enter_thresholds"].append(kwargs.get("threshold"))
            return frame["n"] >= 2
        if target == "mirror/road_to_mir/dreaming_star/select_star_confirm_assets.png":
            return frame["n"] >= 2
        return False

    auto.click_element.side_effect = click_element
    monkeypatch.setattr(mod, "auto", auto)

    mirror = _make_mirror([1, 2, 0, 0, 0, 0, 0, 0, 0, 0])
    mirror.enter_mir_with_star()

    # Bonus 0 clicked once + bonus 1 clicked twice (base + plus) = 3 total across all frames
    assert auto.mouse_action_with_pos.call_count == 3
    assert all(t == 0.75 for t in frame["enter_thresholds"])


def test_enter_mir_with_star_all_zeros_skips_starlight_clicks(monkeypatch):
    monkeypatch.setattr(mod, "sleep", lambda _: None)
    monkeypatch.setattr(mod, "retry", lambda: True)
    monkeypatch.setattr(mod, "cfg", SimpleNamespace(set_win_size=1440))

    entered = {"done": False, "threshold": None}
    auto = MagicMock()
    auto.take_screenshot.return_value = object()
    auto.find_element.side_effect = lambda target, **kwargs: (
        (2000, 100) if target == "mirror/road_to_mir/dreaming_star/coins_assets.png" else None
    )

    def click_element(target, **kwargs):
        if target == "mirror/road_to_mir/dreaming_star/dreaming_star_enter_assets.png":
            entered["done"] = True
            entered["threshold"] = kwargs.get("threshold")
            return True
        if target == "mirror/road_to_mir/dreaming_star/select_star_confirm_assets.png":
            return entered["done"]
        return False

    auto.click_element.side_effect = click_element
    monkeypatch.setattr(mod, "auto", auto)

    mirror = _make_mirror([0] * 10)
    mirror.enter_mir_with_star()

    auto.mouse_action_with_pos.assert_not_called()
    assert entered["done"] is True
    assert entered["threshold"] == 0.75
