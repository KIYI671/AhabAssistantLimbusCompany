from tasks.base import back_init_menu as back_init_menu_module
from tasks.base import make_enkephalin_module as enkephalin_module


def test_back_init_menu_closes_event_popup_before_returning(monkeypatch):
    popup_open = True
    clicked = []

    class FakeAuto:
        model = "clam"

        def click_element(self, target, **kwargs):
            nonlocal popup_open
            clicked.append(target)
            if target == "home/close_anniversary_event2_assets.png" and popup_open:
                popup_open = False
                return True
            if target == "home/window_assets.png":
                return True
            return False

        def find_element(self, target, **kwargs):
            if target == "home/mail_assets.png":
                return (1120, 124)
            return None

        def mouse_click_blank(self):
            pass

        def key_press(self, key):
            pass

    monkeypatch.setattr(back_init_menu_module, "auto", FakeAuto())
    monkeypatch.setattr(back_init_menu_module, "ensure_simulator_game_started", lambda: False)
    monkeypatch.setattr(back_init_menu_module, "retry", lambda: True)
    monkeypatch.setattr(back_init_menu_module, "sleep", lambda _s: None)

    assert back_init_menu_module.back_init_menu(allow_restart=False) is True
    assert "home/close_anniversary_event2_assets.png" in clicked[:2]
    assert clicked.index("home/close_anniversary_event2_assets.png") < clicked.index("home/window_assets.png")


def test_make_enkephalin_closes_event_popup_before_opening_panel(monkeypatch):
    popup_open = True
    panel_opened = False
    clicked = []

    class FakeAuto:
        def get_restore_time(self):
            return None

        def take_screenshot(self):
            return object()

        def mouse_to_blank(self):
            pass

        def find_element(self, target, **kwargs):
            if target == "enkephalin/all_in_assets.png" and panel_opened:
                return (850, 326)
            return None

        def click_element(self, target, **kwargs):
            nonlocal popup_open, panel_opened
            clicked.append(target)
            if target == "home/close_anniversary_event2_assets.png" and popup_open:
                popup_open = False
                return True
            if target == "home/enkephalin_box_assets.png" and not popup_open:
                panel_opened = True
                return True
            if target == "enkephalin/all_in_assets.png" and panel_opened:
                return True
            if target in ("enkephalin/enkephalin_confirm_assets.png", "enkephalin/enkephalin_cancel_assets.png"):
                return True
            return False

        def key_press(self, key):
            pass

    monkeypatch.setattr(enkephalin_module, "auto", FakeAuto())
    monkeypatch.setattr(enkephalin_module, "retry", lambda: True)
    monkeypatch.setattr(enkephalin_module, "sleep", lambda _s: None)

    assert enkephalin_module.make_enkephalin_module(cancel=True, skip=False) is True
    assert "home/close_anniversary_event2_assets.png" in clicked[:2]


def test_make_enkephalin_presses_esc_fallback_for_unknown_blocking_popup(monkeypatch):
    unknown_popup = True
    panel_opened = False
    esc_pressed = 0
    now = [100.0]

    class FakeAuto:
        def get_restore_time(self):
            return None

        def take_screenshot(self):
            return object()

        def mouse_to_blank(self):
            pass

        def find_element(self, target, **kwargs):
            if target == "enkephalin/all_in_assets.png" and panel_opened:
                return (850, 326)
            return None

        def click_element(self, target, **kwargs):
            nonlocal panel_opened
            if target == "home/enkephalin_box_assets.png":
                now[0] += 1.0
                if not unknown_popup:
                    panel_opened = True
                return True
            if target == "enkephalin/all_in_assets.png" and panel_opened:
                return True
            if target in ("enkephalin/enkephalin_confirm_assets.png", "enkephalin/enkephalin_cancel_assets.png"):
                return True
            return False

        def key_press(self, key):
            nonlocal unknown_popup, esc_pressed
            if key == "esc":
                esc_pressed += 1
                unknown_popup = False

    import time

    monkeypatch.setattr(enkephalin_module, "auto", FakeAuto())
    monkeypatch.setattr(enkephalin_module, "retry", lambda: True)
    monkeypatch.setattr(enkephalin_module, "sleep", lambda _s: None)
    monkeypatch.setattr(time, "time", lambda: now[0])

    assert enkephalin_module.make_enkephalin_module(cancel=True, skip=False) is True
    assert esc_pressed == 1
