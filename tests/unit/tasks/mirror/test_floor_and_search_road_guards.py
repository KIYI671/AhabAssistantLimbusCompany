from __future__ import annotations

from unittest.mock import MagicMock

from tasks.mirror import get_floor as get_floor_mod
from tasks.mirror import search_road as search_road_mod


def test_get_floor_retries_once_when_setting_panel_not_open(monkeypatch) -> None:
    """首次点击齿轮未弹出设置面板时应自动重试 1 次并成功识别楼层。"""
    monkeypatch.setattr(get_floor_mod, "sleep", lambda *_: None)

    fake_auto = MagicMock()
    panel_checks = {"n": 0}

    def find_element(target, **_kw):
        if target == "mirror/road_in_mir/setting_assets.png":
            return (1800, 60)
        if target == "mirror/road_in_mir/to_window_assets.png":
            panel_checks["n"] += 1
            # 第 1 次点击后未弹、第 2 轮预检仍未弹，第 2 次点击后成功弹出
            return (1000, 800) if panel_checks["n"] >= 3 else None
        return None

    fake_auto.find_element.side_effect = find_element
    fake_auto.find_regions_by_color.return_value = [(800, 520), (1000, 520)]
    monkeypatch.setattr(get_floor_mod, "auto", fake_auto)

    assert get_floor_mod.get_floor(previous_floor=2) == 3
    assert fake_auto.mouse_action_with_pos.call_count == 2
    assert fake_auto.mouse_click_blank.call_count == 1


def test_get_floor_detects_late_opening_panel_without_double_clicking_gear(monkeypatch) -> None:
    """首轮点击后面板晚到展开时，第二轮预检应直接命中而不重复点齿轮把面板关掉。"""
    monkeypatch.setattr(get_floor_mod, "sleep", lambda *_: None)

    fake_auto = MagicMock()
    panel_checks = {"n": 0}

    def find_element(target, **_kw):
        if target == "mirror/road_in_mir/setting_assets.png":
            return (1800, 60)
        if target == "mirror/road_in_mir/to_window_assets.png":
            panel_checks["n"] += 1
            # 第 1 次检查未弹，第 2 轮预检（第 2 次调用）时已晚到弹出
            return (1000, 800) if panel_checks["n"] == 2 else None
        return None

    fake_auto.find_element.side_effect = find_element
    fake_auto.find_regions_by_color.return_value = [(800, 520)]
    monkeypatch.setattr(get_floor_mod, "auto", fake_auto)

    assert get_floor_mod.get_floor(previous_floor=1) == 2
    assert fake_auto.mouse_action_with_pos.call_count == 1
    assert fake_auto.mouse_click_blank.call_count == 1


def test_search_road_returns_empty_instead_of_typeerror_when_bus_missing(monkeypatch) -> None:
    """巴士图标未被识别（bus=None）时应安全返回 ([], []) 而非抛 TypeError。"""
    monkeypatch.setattr(search_road_mod, "sleep", lambda *_: None)

    fake_auto = MagicMock()
    fake_auto.click_element.return_value = False
    fake_auto.find_element.return_value = None
    fake_auto.get_restore_time.return_value = None
    monkeypatch.setattr(search_road_mod, "auto", fake_auto)
    monkeypatch.setattr(search_road_mod.cfg, "set_win_size", 1080)

    called_identify = {"n": 0}
    monkeypatch.setattr(
        search_road_mod,
        "identify_nodes",
        lambda *_a, **_kw: called_identify.__setitem__("n", called_identify["n"] + 1),
    )

    directions, road_classes = search_road_mod.search_road_from_road_map()
    assert directions == []
    assert road_classes == []
    assert called_identify["n"] == 0
