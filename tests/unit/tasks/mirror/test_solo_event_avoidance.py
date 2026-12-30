from unittest.mock import MagicMock

from tasks.mirror import mirror as mod


def test_solo_mode_avoids_unknown_before_fallback_branches(monkeypatch):
    monkeypatch.setattr(mod, "sleep", lambda _: None)
    monkeypatch.setattr(mod, "retry", lambda: True)

    state = {"step": 0, "avoid_calls": []}
    auto = MagicMock()
    auto.take_screenshot.return_value = object()

    def find_element(target, **kwargs):
        # event_chance starts at 15 and drops by 1 per avoid call:
        # 12 avoid calls drive event_chance from 15 down to 3 (past both <10 and <5 fallbacks)
        if state["step"] >= 12 and target == "mirror/road_in_mir/legend_assets.png":
            return (100, 100)
        if target == "event/unknown_event.png":
            return (500, 300)
        return None

    def click_element(target, **kwargs):
        if target == "event/select_first_option_assets.png":
            raise AssertionError("Should not blind-click first option when unknown_event is visible in solo mode")
        return False

    def avoid(unknown_pos=None):
        state["avoid_calls"].append(unknown_pos)
        state["step"] += 1
        return True

    auto.find_element.side_effect = find_element
    auto.click_element.side_effect = click_element
    monkeypatch.setattr(mod, "auto", auto)
    monkeypatch.setattr(mod.event_handling, "click_option_avoiding_unknown", avoid)

    mirror = mod.Mirror.__new__(mod.Mirror)
    mirror.defense_for_solo = True
    mirror.event_total_time = 0.0
    mirror.event_times = 0
    mirror.event_handling()

    assert len(state["avoid_calls"]) == 12
    assert all(pos == (500, 300) for pos in state["avoid_calls"])
    assert (500, 300) not in [call.args for call in auto.mouse_click.call_args_list]
