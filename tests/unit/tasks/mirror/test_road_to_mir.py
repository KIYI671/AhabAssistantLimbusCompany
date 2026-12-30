from unittest.mock import MagicMock

from tasks.mirror import mirror as mod


def test_road_to_mir_refreshes_ui_and_exits_when_mirror_button_stuck(monkeypatch):
    monkeypatch.setattr(mod, "sleep", lambda _: None)
    monkeypatch.setattr(mod, "retry", lambda: True)
    monkeypatch.setattr(mod.ImageUtils, "load_image", staticmethod(lambda *args, **kwargs: object()))
    monkeypatch.setattr(mod.ImageUtils, "get_bbox", staticmethod(lambda *args, **kwargs: (100, 100, 200, 200)))
    back_mock = MagicMock()
    monkeypatch.setattr(mod, "back_init_menu", back_mock)

    clicks = []
    auto = MagicMock()
    auto.take_screenshot.return_value = object()
    auto.find_element.return_value = None

    def click_element(target, **kwargs):
        if target == "home/mirror_dungeons_assets.png":
            clicks.append(target)
            return True
        if target == "home/window_assets.png":
            clicks.append(target)
            return True
        return False

    auto.click_element.side_effect = click_element
    monkeypatch.setattr(mod, "auto", auto)

    mirror = mod.Mirror.__new__(mod.Mirror)
    mirror.road_to_mir()

    assert clicks.count("home/mirror_dungeons_assets.png") == 30
    assert clicks.count("home/window_assets.png") == 6
    back_mock.assert_called_once()
