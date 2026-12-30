from unittest.mock import MagicMock

from tasks.daily import luxcavation as mod


def test_thread_luxcavation_does_not_press_esc_on_exp_default_page(monkeypatch):
    monkeypatch.setattr(mod, "sleep", lambda _: None)
    state = {"switched": False}
    auto = MagicMock()
    auto.take_screenshot.return_value = object()

    def find_element(target, **kwargs):
        if state["switched"] and target == "teams/identify_assets.png":
            return (100, 100)
        if target in ("home/first_prompt_assets.png", "home/back_assets.png"):
            return (100, 100)
        if target in ("luxcavation/exp_enter.png", "luxcavation/thread_assets.png"):
            return (300, 300)
        return None

    def click_element(target, **kwargs):
        if target == "luxcavation/thread_assets.png":
            state["switched"] = True
            return True
        return False

    auto.find_element.side_effect = find_element
    auto.click_element.side_effect = click_element
    monkeypatch.setattr(mod, "auto", auto)

    mod.thread_luxcavation(combat_count=1)
    assert state["switched"] is True
    auto.key_press.assert_not_called()


def test_thread_luxcavation_presses_esc_on_real_first_prompt(monkeypatch):
    monkeypatch.setattr(mod, "sleep", lambda _: None)
    state = {"dismissed": False}
    auto = MagicMock()
    auto.take_screenshot.return_value = object()

    def find_element(target, **kwargs):
        if state["dismissed"] and target == "teams/identify_assets.png":
            return (100, 100)
        if not state["dismissed"] and target in ("home/first_prompt_assets.png", "home/back_assets.png"):
            return (100, 100)
        return None

    def key_press(key):
        if key == "esc":
            state["dismissed"] = True

    auto.find_element.side_effect = find_element
    auto.key_press.side_effect = key_press
    monkeypatch.setattr(mod, "auto", auto)

    mod.thread_luxcavation(combat_count=1)
    assert state["dismissed"] is True
    auto.key_press.assert_called_once_with("esc")
