from unittest.mock import MagicMock

import pytest

from module.automation import TextMatchResult
from tasks.mirror import select_theme_pack as mod


@pytest.mark.parametrize(
    "gift_target",
    [
        "mirror/road_in_mir/acquire_ego_gift_card.png",
        "mirror/road_in_mir/acquire_ego_gift_box_assets.png",
        "mirror/road_in_mir/ego_gift_get_confirm_assets.png",
    ],
)
def test_drag_select_pack_accepts_ego_gift_screens(monkeypatch, gift_target):
    monkeypatch.setattr(mod, "sleep", lambda _: None)
    now = 0.0

    def fake_monotonic():
        nonlocal now
        now += 0.1
        return now

    monkeypatch.setattr(mod, "monotonic", fake_monotonic)

    auto = MagicMock()
    auto.take_screenshot.return_value = object()
    auto.find_element.side_effect = lambda target, **kwargs: (100, 100) if target == gift_target else None
    monkeypatch.setattr(mod, "auto", auto)

    assert mod._drag_select_pack((500, 500), timeout=5.0, interval=0.0) is True
    auto.mouse_drag_down.assert_called_once_with(500, 500)


def test_select_theme_pack_returns_without_back_init_menu_when_drag_unconfirmed(monkeypatch):
    monkeypatch.setattr(mod, "sleep", lambda _: None)
    monkeypatch.setattr(mod, "_drag_select_pack", lambda pack: False)
    back_mock = MagicMock()
    monkeypatch.setattr(mod, "back_init_menu", back_mock)
    monkeypatch.setattr(mod.theme_list, "preferred_thresholds", 10)
    monkeypatch.setattr(
        mod.theme_list,
        "get_effective_theme_pack_list",
        lambda *args, **kwargs: {"测试": 100},
    )

    auto = MagicMock()
    auto.take_screenshot.return_value = object()

    def find_element(target, **kwargs):
        if target == "mirror/road_in_mir/legend_assets.png":
            return None
        if target == "mirror/theme_pack/theme_pack_features.png":
            return [(500, 400)]
        return None

    auto.find_element.side_effect = find_element
    auto.find_language_text.return_value = TextMatchResult(value=100, text="测试", position=(500, 400))
    monkeypatch.setattr(mod, "auto", auto)

    mod.select_theme_pack(hard_mode=False, floor=1, team_num=1, use_custom_theme_pack_weight=False)
    back_mock.assert_not_called()


def test_select_theme_pack_calls_back_init_menu_once_on_timeout(monkeypatch):
    monkeypatch.setattr(mod, "sleep", lambda _: None)
    back_mock = MagicMock()
    monkeypatch.setattr(mod, "back_init_menu", back_mock)
    monkeypatch.setattr(
        mod.theme_list,
        "get_effective_theme_pack_list",
        lambda *args, **kwargs: {"未知": -5},
    )

    auto = MagicMock()
    auto.take_screenshot.return_value = object()
    auto.find_element.return_value = None
    auto.click_element.return_value = False
    monkeypatch.setattr(mod, "auto", auto)

    mod.select_theme_pack(hard_mode=False, floor=1, team_num=1, use_custom_theme_pack_weight=False)
    back_mock.assert_called_once()
