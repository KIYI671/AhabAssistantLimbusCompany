from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import numpy as np
from PIL import Image

from tasks.mirror import in_shop
from tasks.mirror.in_shop import (
    OWNED_GIFT_LIST_ROI_1440,
    SHOP_REFRESH_DIFF_ROI_1440,
    SHOP_SHELF_ROI_1440,
    Shop,
    _has_frame_changed,
    _scale_roi,
)


def _make_team_setting(**overrides) -> SimpleNamespace:
    defaults = dict(
        team_system=4,  # poise
        sinner_order=[1, 2, 3, 4, 5, 6, 0, 0, 0, 0, 0, 0],
        system_burn=False,
        system_bleed=False,
        system_tremor=True,
        system_rupture=False,
        system_poise=False,
        system_sinking=False,
        system_charge=False,
        system_slash=False,
        system_pierce=False,
        system_blunt=False,
        shop_strategy=0,
        do_not_heal=True,
        do_not_buy=False,
        do_not_fuse=True,
        do_not_sell=True,
        do_not_enhance=True,
        aggressive_save_systems=False,
        only_aggressive_fuse=False,
        do_not_system_fuse=False,
        only_system_fuse=False,
        after_level_IV=False,
        after_level_IV_select=0,
        shopping_strategy=False,
        shopping_strategy_select=0,
        second_system=True,
        second_system_select=3,  # rupture
        second_system_setting=1,
        second_system_action=[0, 1, 1, 0],
        skill_replacement=False,
        skill_replacement_select=0,
        skill_replacement_mode=4,
        max_keyword_refresh=1,
        max_normal_refresh=1,
        ignore_shop=[0, 0, 0, 1, 1],
        aggressive_also_enhance=False,
    )
    defaults.update(overrides)
    return SimpleNamespace(**defaults)


def test_shop_rois_exclude_right_edge_false_positives() -> None:
    shelf_1080 = _scale_roi(SHOP_SHELF_ROI_1440, win_size=1080)
    sell_1080 = _scale_roi(OWNED_GIFT_LIST_ROI_1440, win_size=1080)

    # 真实商品槽位（1080p）全部落在货架 ROI 内
    for real_pt in [(970, 662), (1201, 431), (1431, 431), (1661, 431)]:
        assert shelf_1080[0] <= real_pt[0] <= shelf_1080[2]
        assert shelf_1080[1] <= real_pt[1] <= shelf_1080[3]
    # 右边缘 shop_rupture 假目标 (1830, 580) 被排除
    assert 1830 > shelf_1080[2]

    # 出售 ROI 必须以 (0, 0) 为起点，保证 find_image_element 坐标无偏移
    assert sell_1080[0] == 0 and sell_1080[1] == 0
    for real_owned in [(1068, 430), (1619, 705)]:
        assert real_owned[0] <= sell_1080[2]
        assert real_owned[1] <= sell_1080[3]
    # 右边缘 burn.png 假目标 (1825, 579) 被排除
    assert 1825 > sell_1080[2]


def test_has_frame_changed_detects_static_vs_refreshed_shelf() -> None:
    base = np.full((540, 855), 120, dtype=np.uint8)
    almost_same = np.full((540, 855), 121, dtype=np.uint8)
    # 模拟仅局部饰品图标变化（占货架区 3% 像素，灰度变化 40，全局均值仅 1.2 < 1.5 但变化占比 3% >= 1.5%）
    partial_card_refreshed = base.copy()
    partial_card_refreshed[100:220, 100:220] = 160

    assert _has_frame_changed(base, almost_same) is False
    assert _has_frame_changed(base, partial_card_refreshed) is True
    assert _has_frame_changed(None, base) is True

    diff_1080 = _scale_roi(SHOP_REFRESH_DIFF_ROI_1440, win_size=1080)
    # 纯货架对比区不包含左半屏静态菜单（x1 > 800），且涵盖 4 列真实商品槽
    assert diff_1080[0] > 800
    for real_pt in [(970, 662), (1201, 431), (1431, 431), (1661, 431)]:
        assert diff_1080[0] <= real_pt[0] <= diff_1080[2]
        assert diff_1080[1] <= real_pt[1] <= diff_1080[3]


def test_buy_gifts_clears_counts_after_refresh_and_separates_systems(monkeypatch) -> None:
    """复现 #1133：首轮买主体系后，第二体系不被切掉；刷新成功后计数清零，新刷主体系不被漏买。"""
    monkeypatch.setattr(in_shop, "sleep", lambda *_: None)
    monkeypatch.setattr(in_shop, "retry", lambda: True)
    monkeypatch.setattr(in_shop, "must_purchase", [])

    fake_auto = MagicMock()
    round_state = {"shelf_ver": 0, "poise_calls": 0, "rupture_calls": 0}
    bought_coords: list[tuple[int, int]] = []
    seen_crops: list[tuple | None] = []

    def make_img(val: int) -> Image.Image:
        return Image.fromarray(np.full((1080, 1920), val, dtype=np.uint8))

    fake_auto.screenshot = make_img(50)

    def take_screenshot(*_a, **_kw):
        return fake_auto.screenshot

    def find_element(target, find_type="image", threshold=0.8, take_screenshot=False, my_crop=None, **_kw):
        if target == "mirror/shop/enhance_gifts/shop_poise.png":
            seen_crops.append(my_crop)
            round_state["poise_calls"] += 1
            if round_state["poise_calls"] == 1:
                return [(1431, 431)]
            if round_state["poise_calls"] == 2:
                # 刷新后新货架上的单个本体系饰品：若未清零 complete_count，会被 points[:-1] 切空
                return [(1201, 431)]
            return []
        if target == "mirror/shop/enhance_gifts/shop_rupture.png":
            seen_crops.append(my_crop)
            round_state["rupture_calls"] += 1
            if round_state["rupture_calls"] == 1:
                # 首轮刚买过 1 个 poise，rupture 体系仍应买下它，不能被 poise 的计数切掉
                return [(1661, 431)]
            return []
        if target == "mirror/shop/shop_coins_assets.png":
            return (826, 205)
        if target == "mirror/shop/refresh_keyword_confirm_assets.png":
            return None
        return None

    def click_element(target, **_kw):
        if target == "mirror/shop/purchase_assets.png":
            return True
        if target == "mirror/road_in_mir/ego_gift_get_confirm_assets.png":
            return True
        if target == "mirror/shop/refresh_keyword_assets.png":
            return True
        if target == "mirror/shop/keyword/keyword_poise.png":
            return True
        if target == "mirror/shop/refresh_keyword_confirm_assets.png":
            round_state["shelf_ver"] += 1
            fake_auto.screenshot = make_img(150)
            return True
        if target == "mirror/shop/refresh_assets.png":
            return False
        return False

    def mouse_action_with_pos(pos, **_kw):
        bought_coords.append(pos)
        return True

    fake_auto.take_screenshot.side_effect = take_screenshot
    fake_auto.find_element.side_effect = find_element
    fake_auto.click_element.side_effect = click_element
    fake_auto.mouse_action_with_pos.side_effect = mouse_action_with_pos

    monkeypatch.setattr(in_shop, "auto", fake_auto)
    monkeypatch.setattr(in_shop.cfg, "set_win_size", 1080)

    shop = Shop(_make_team_setting(max_keyword_refresh=1, max_normal_refresh=0))
    moneys = iter([500, 150])
    monkeypatch.setattr(shop, "_get_cost", lambda: next(moneys, 0))

    shop.buy_gifts()

    assert bought_coords == [(1431, 431), (1661, 431), (1201, 431)]
    expected_roi = _scale_roi(SHOP_SHELF_ROI_1440, win_size=1080)
    assert all(crop == expected_roi for crop in seen_crops)


def test_refresh_retries_when_first_click_swallowed(monkeypatch) -> None:
    """关键词刷新首点未弹窗、普通刷新首点画面未变时，均自动重试并在生效后正常进入下一轮。"""
    monkeypatch.setattr(in_shop, "sleep", lambda *_: None)
    monkeypatch.setattr(in_shop, "retry", lambda: True)
    monkeypatch.setattr(in_shop, "must_purchase", [])

    fake_auto = MagicMock()
    kw_clicks = {"n": 0}
    norm_clicks = {"n": 0}

    def make_img(val: int) -> Image.Image:
        return Image.fromarray(np.full((1080, 1920), val, dtype=np.uint8))

    fake_auto.screenshot = make_img(40)
    fake_auto.take_screenshot.side_effect = lambda *_a, **_kw: fake_auto.screenshot

    def find_element(target, **_kw):
        if target in (
            "mirror/shop/enhance_gifts/shop_poise.png",
            "mirror/shop/enhance_gifts/shop_rupture.png",
        ):
            return []
        if target == "mirror/shop/refresh_keyword_confirm_assets.png":
            return None
        return None

    def click_element(target, **_kw):
        if target == "mirror/shop/refresh_keyword_assets.png":
            kw_clicks["n"] += 1
            return True
        if target == "mirror/shop/keyword/keyword_poise.png":
            # 第 1 次点关键词刷新被吞没弹窗，第 2 次成功打开
            return kw_clicks["n"] >= 2
        if target == "mirror/shop/refresh_keyword_confirm_assets.png":
            return True
        if target == "mirror/shop/refresh_assets.png":
            norm_clicks["n"] += 1
            # 第 1 次点普通刷新画面纹丝不动，第 2 次真正刷新货架
            if norm_clicks["n"] >= 2:
                fake_auto.screenshot = make_img(180)
            return True
        return False

    fake_auto.find_element.side_effect = find_element
    fake_auto.click_element.side_effect = click_element

    monkeypatch.setattr(in_shop, "auto", fake_auto)
    monkeypatch.setattr(in_shop.cfg, "set_win_size", 1080)

    shop = Shop(_make_team_setting(second_system=False, max_keyword_refresh=1, max_normal_refresh=1))
    # 金额序列：进店读钱 600 -> 关键词刷新后 400 -> 普通刷新第1次失败后复查钱仍400 -> 普通刷新第2次成功后继续循环读钱 350
    moneys = iter([600, 400, 400, 350])
    monkeypatch.setattr(shop, "_get_cost", lambda: next(moneys, 0))

    shop.buy_gifts()

    assert kw_clicks["n"] == 2
    assert norm_clicks["n"] == 2


def test_normal_refresh_falls_back_to_money_decrease(monkeypatch) -> None:
    """画面差异低于阈值但经费明显减少时，普通刷新兜底判定成功并进入下一轮购买。"""
    monkeypatch.setattr(in_shop, "sleep", lambda *_: None)
    monkeypatch.setattr(in_shop, "retry", lambda: True)
    monkeypatch.setattr(in_shop, "must_purchase", [])

    fake_auto = MagicMock()
    static_img = Image.fromarray(np.full((1080, 1920), 100, dtype=np.uint8))
    fake_auto.screenshot = static_img
    fake_auto.take_screenshot.return_value = static_img

    poise_scans = {"n": 0}
    norm_clicks = {"n": 0}

    def find_element(target, **_kw):
        if target == "mirror/shop/enhance_gifts/shop_poise.png":
            poise_scans["n"] += 1
            return []
        return None

    def click_element(target, **_kw):
        if target == "mirror/shop/refresh_assets.png":
            norm_clicks["n"] += 1
            return True
        return False

    fake_auto.find_element.side_effect = find_element
    fake_auto.click_element.side_effect = click_element

    monkeypatch.setattr(in_shop, "auto", fake_auto)
    monkeypatch.setattr(in_shop.cfg, "set_win_size", 1080)

    shop = Shop(_make_team_setting(second_system=False, max_keyword_refresh=0, max_normal_refresh=1))
    # 首轮经费 400 -> 普通刷新后画面未变但经费降至 300（兜底成功）-> 第 2 轮经费 300 退出
    moneys = iter([400, 300, 300])
    monkeypatch.setattr(shop, "_get_cost", lambda: next(moneys, 0))

    shop.buy_gifts()

    assert norm_clicks["n"] == 1
    assert poise_scans["n"] == 2


def test_keyword_refresh_aborts_if_confirm_popup_never_closes(monkeypatch) -> None:
    """关键词刷新确认弹窗在多次重试后仍未关闭时，安全退出而不是伪判成功。"""
    monkeypatch.setattr(in_shop, "sleep", lambda *_: None)
    monkeypatch.setattr(in_shop, "retry", lambda: True)
    monkeypatch.setattr(in_shop, "must_purchase", [])

    fake_auto = MagicMock()
    static_img = Image.fromarray(np.full((1080, 1920), 90, dtype=np.uint8))
    fake_auto.screenshot = static_img
    fake_auto.take_screenshot.return_value = static_img

    poise_scans = {"n": 0}

    def find_element(target, **_kw):
        if target == "mirror/shop/enhance_gifts/shop_poise.png":
            poise_scans["n"] += 1
            return []
        if target == "mirror/shop/refresh_keyword_confirm_assets.png":
            return (960, 720)
        return None

    def click_element(target, **_kw):
        return target in (
            "mirror/shop/refresh_keyword_assets.png",
            "mirror/shop/keyword/keyword_poise.png",
            "mirror/shop/refresh_keyword_confirm_assets.png",
        )

    fake_auto.find_element.side_effect = find_element
    fake_auto.click_element.side_effect = click_element

    monkeypatch.setattr(in_shop, "auto", fake_auto)
    monkeypatch.setattr(in_shop.cfg, "set_win_size", 1080)

    shop = Shop(_make_team_setting(second_system=False, max_keyword_refresh=1, max_normal_refresh=0))
    monkeypatch.setattr(shop, "_get_cost", lambda: 500)

    shop.buy_gifts()

    # 未伪判刷新成功，因此不会多跑一轮空扫
    assert poise_scans["n"] == 1


def test_sell_gifts_skips_false_match_without_confirm_loop(monkeypatch) -> None:
    """复现 #1134：命中某位置但未弹出出售确认按钮时，不空转 21 次，立即跳过该坐标。"""
    monkeypatch.setattr(in_shop, "sleep", lambda *_: None)
    monkeypatch.setattr(in_shop, "retry", lambda: True)
    monkeypatch.setattr(in_shop, "must_be_abandoned", [])

    fake_auto = MagicMock()
    fake_auto.take_screenshot.return_value = Image.fromarray(np.zeros((1080, 1920), dtype=np.uint8))
    seen_crops: list[tuple | None] = []

    def find_element(target, my_crop=None, **_kw):
        if target == "mirror/shop/enhance_gifts/tremor.png":
            seen_crops.append(my_crop)
            return (1200, 500)
        return None

    fake_auto.find_element.side_effect = find_element
    fake_auto.click_element.return_value = False

    monkeypatch.setattr(in_shop, "auto", fake_auto)
    monkeypatch.setattr(in_shop.cfg, "set_win_size", 1080)
    monkeypatch.setattr(in_shop.cfg, "mouse_action_interval", 0.0)

    shop = Shop(_make_team_setting(do_not_sell=False, second_system=False))
    shop.sell_gifts()

    # 只尝试点了一次假位置，不会死循环 21 次
    assert fake_auto.mouse_click.call_count == 1
    assert seen_crops[0] == _scale_roi(OWNED_GIFT_LIST_ROI_1440, win_size=1080)


def test_refresh_gives_up_cleanly_after_max_attempts(monkeypatch) -> None:
    """刷新按钮多次点空时达到重试上限即安全退出，不陷入死循环。"""
    monkeypatch.setattr(in_shop, "sleep", lambda *_: None)
    monkeypatch.setattr(in_shop, "retry", lambda: True)
    monkeypatch.setattr(in_shop, "must_purchase", [])

    fake_auto = MagicMock()
    static_img = Image.fromarray(np.full((1080, 1920), 80, dtype=np.uint8))
    fake_auto.screenshot = static_img
    fake_auto.take_screenshot.return_value = static_img

    kw_tries = {"n": 0}
    norm_tries = {"n": 0}

    def find_element(target, **_kw):
        if "enhance_gifts/shop_" in target:
            return []
        return None

    def click_element(target, **_kw):
        if target == "mirror/shop/refresh_keyword_assets.png":
            kw_tries["n"] += 1
            return True
        if target == "mirror/shop/refresh_assets.png":
            norm_tries["n"] += 1
            return True
        return False

    fake_auto.find_element.side_effect = find_element
    fake_auto.click_element.side_effect = click_element

    monkeypatch.setattr(in_shop, "auto", fake_auto)
    monkeypatch.setattr(in_shop.cfg, "set_win_size", 1080)

    shop = Shop(_make_team_setting(second_system=False, max_keyword_refresh=1, max_normal_refresh=1))
    monkeypatch.setattr(shop, "_get_cost", lambda: 500)

    shop.buy_gifts()

    assert kw_tries["n"] == 3
    assert norm_tries["n"] == 3


def test_second_system_bleed_checks_white_gossypium(monkeypatch) -> None:
    """第二体系为 bleed 时应触发白棉花文本检查（修复原代码误判 self.system 的笔误）。"""
    monkeypatch.setattr(in_shop, "sleep", lambda *_: None)
    monkeypatch.setattr(in_shop, "retry", lambda: True)
    monkeypatch.setattr(in_shop, "must_purchase", [])

    fake_auto = MagicMock()
    img = Image.fromarray(np.zeros((1080, 1920), dtype=np.uint8))
    fake_auto.screenshot = img
    fake_auto.take_screenshot.return_value = img
    fake_auto.find_language_text.return_value = True

    def find_element(target, **_kw):
        if target == "mirror/shop/enhance_gifts/shop_bleed.png":
            return [(1431, 431)]
        if target == "mirror/shop/enhance_gifts/shop_poise.png":
            return []
        return None

    fake_auto.find_element.side_effect = find_element
    fake_auto.click_element.return_value = False

    monkeypatch.setattr(in_shop, "auto", fake_auto)
    monkeypatch.setattr(in_shop.cfg, "set_win_size", 1080)
    monkeypatch.setattr(in_shop.cfg, "not_skip_whitegossypium", False)

    shop = Shop(
        _make_team_setting(
            team_system=4,  # poise
            second_system=True,
            second_system_select=1,  # bleed
            max_keyword_refresh=0,
            max_normal_refresh=0,
        )
    )
    monkeypatch.setattr(shop, "_get_cost", lambda: 100)

    shop.buy_gifts()

    fake_auto.find_language_text.assert_called_once()
    # 命中白棉花后直接 continue，绝不继续尝试点击购买按钮
    purchased = [
        call.args[0]
        for call in fake_auto.click_element.call_args_list
        if call.args and call.args[0] == "mirror/shop/purchase_assets.png"
    ]
    assert purchased == []


def test_bleed_white_gossypium_skips_without_purchasing_and_empty_resort_is_noop(monkeypatch) -> None:
    """主体系为 bleed 命中白棉花后直接 continue 跳过，且最后一个饰品买完后 re_sort_points 不再空查硬币。"""
    monkeypatch.setattr(in_shop, "sleep", lambda *_: None)
    monkeypatch.setattr(in_shop, "retry", lambda: True)
    monkeypatch.setattr(in_shop, "must_purchase", [])

    fake_auto = MagicMock()
    img = Image.fromarray(np.zeros((1080, 1920), dtype=np.uint8))
    fake_auto.screenshot = img
    fake_auto.take_screenshot.return_value = img

    clicked_gifts: list[tuple[int, int]] = []
    purchase_targets: list[tuple[int, int]] = []
    coin_queries = {"n": 0}

    def mouse_action_with_pos(pos, **_kw):
        clicked_gifts.append(pos)
        return True

    def find_language_text(*_a, **_kw):
        # 第 1 个饰品是白棉花，第 2 个饰品是普通流血饰品
        return len(clicked_gifts) == 1

    def find_element(target, **_kw):
        if target == "mirror/shop/enhance_gifts/shop_bleed.png":
            return [(1201, 431), (1431, 431)]
        if target == "mirror/shop/shop_coins_assets.png":
            coin_queries["n"] += 1
            return (826, 205)
        return None

    def click_element(target, **_kw):
        if target == "mirror/shop/purchase_assets.png":
            purchase_targets.append(clicked_gifts[-1])
            return True
        if target == "mirror/road_in_mir/ego_gift_get_confirm_assets.png":
            return True
        return False

    fake_auto.mouse_action_with_pos.side_effect = mouse_action_with_pos
    fake_auto.find_language_text.side_effect = find_language_text
    fake_auto.find_element.side_effect = find_element
    fake_auto.click_element.side_effect = click_element

    monkeypatch.setattr(in_shop, "auto", fake_auto)
    monkeypatch.setattr(in_shop.cfg, "set_win_size", 1080)
    monkeypatch.setattr(in_shop.cfg, "not_skip_whitegossypium", False)

    shop = Shop(
        _make_team_setting(
            team_system=1,  # bleed
            second_system=False,
            max_keyword_refresh=0,
            max_normal_refresh=0,
        )
    )
    monkeypatch.setattr(shop, "_get_cost", lambda: 100)

    shop.buy_gifts()

    assert clicked_gifts == [(1201, 431), (1431, 431)]
    assert purchase_targets == [(1431, 431)]
    # 第 2 个（最后一个）饰品买完后 system_gift 为空，re_sort_points 直接返回不再查 shop_coins_assets.png
    assert coin_queries["n"] == 0
