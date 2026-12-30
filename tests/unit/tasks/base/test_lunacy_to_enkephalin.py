from unittest.mock import MagicMock

from tasks.base import make_enkephalin_module as mod


def test_lunacy_to_enkephalin_takes_fresh_screenshot_before_switching(monkeypatch):
    monkeypatch.setattr(mod, "sleep", lambda _: None)
    monkeypatch.setattr(mod, "retry", lambda: True)
    monkeypatch.setattr(mod, "make_enkephalin_module", MagicMock(return_value=True))

    state = {"on_lunacy": False, "bought": False, "screenshots": 0}
    auto = MagicMock()

    def take_screenshot():
        state["screenshots"] += 1
        return object()

    def find_element(target, **kwargs):
        if target == "enkephalin/enkephalin_cancel_assets.png":
            return (700, 800)
        if target == "enkephalin/all_in_assets.png":
            return None if state["on_lunacy"] else (1200, 500)
        if target == "enkephalin/lunacy_spend_26_assets.png":
            return (900, 450) if (state["on_lunacy"] and not state["bought"]) else None
        return None

    def click_element(target, **kwargs):
        if target == "enkephalin/use_lunacy_assets.png":
            assert state["screenshots"] >= 1
            state["on_lunacy"] = True
            return True
        if target == "enkephalin/enkephalin_confirm_assets.png":
            state["bought"] = True
            return True
        return False

    auto.take_screenshot.side_effect = take_screenshot
    auto.find_element.side_effect = find_element
    auto.click_element.side_effect = click_element
    monkeypatch.setattr(mod, "auto", auto)

    mod.lunacy_to_enkephalin(times=1)
    assert state["on_lunacy"] is True
    assert state["bought"] is True


def test_lunacy_to_enkephalin_fallback_uses_template_anchor_on_miss(monkeypatch):
    monkeypatch.setattr(mod, "sleep", lambda _: None)
    monkeypatch.setattr(mod, "retry", lambda: True)
    monkeypatch.setattr(mod, "make_enkephalin_module", MagicMock(return_value=True))

    state = {"on_lunacy": False, "bought": False}
    auto = MagicMock()
    auto.take_screenshot.return_value = object()
    auto.get_template_position.return_value = (950, 339)

    def find_element(target, **kwargs):
        if target == "enkephalin/enkephalin_cancel_assets.png":
            return (700, 800)
        if target == "enkephalin/all_in_assets.png":
            return None if state["on_lunacy"] else (1200, 500)
        if target == "enkephalin/lunacy_spend_26_assets.png":
            return (900, 450) if (state["on_lunacy"] and not state["bought"]) else None
        return None

    def mouse_click(x, y):
        if (x, y) == (950, 339):
            state["on_lunacy"] = True

    def click_element(target, **kwargs):
        if target == "enkephalin/enkephalin_confirm_assets.png":
            state["bought"] = True
            return True
        return False

    auto.find_element.side_effect = find_element
    auto.mouse_click.side_effect = mouse_click
    auto.click_element.side_effect = click_element
    monkeypatch.setattr(mod, "auto", auto)

    mod.lunacy_to_enkephalin(times=1)
    auto.get_template_position.assert_called_once_with("enkephalin/use_lunacy_assets.png", "center")
    auto.mouse_click.assert_called_once_with(950, 339)
    assert state["bought"] is True


def test_lunacy_to_enkephalin_aborts_when_panel_not_open(monkeypatch):
    monkeypatch.setattr(mod, "sleep", lambda _: None)
    monkeypatch.setattr(mod, "make_enkephalin_module", MagicMock(return_value=True))

    auto = MagicMock()
    auto.take_screenshot.return_value = object()
    auto.find_element.return_value = None
    auto.click_element.return_value = False
    monkeypatch.setattr(mod, "auto", auto)

    mod.lunacy_to_enkephalin(times=2)
    auto.mouse_click.assert_not_called()
    auto.get_template_position.assert_not_called()
    # Purchase loop must not run when tab switch failed
    searched_targets = [call.args[0] for call in auto.find_element.call_args_list]
    assert "enkephalin/lunacy_spend_26_assets.png" in searched_targets
    assert "enkephalin/enkephalin_confirm_assets.png" not in [
        call.args[0] for call in auto.click_element.call_args_list
    ]


def test_lunacy_to_enkephalin_zero_times_skips_tab_switch(monkeypatch):
    make_mock = MagicMock(return_value=True)
    monkeypatch.setattr(mod, "make_enkephalin_module", make_mock)
    auto = MagicMock()
    monkeypatch.setattr(mod, "auto", auto)

    mod.lunacy_to_enkephalin(times=0)
    make_mock.assert_called_once_with(cancel=True, skip=False, task_name="狂气换体")
    auto.click_element.assert_not_called()
    auto.take_screenshot.assert_not_called()
