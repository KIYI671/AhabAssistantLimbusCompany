from __future__ import annotations

import time
from types import SimpleNamespace
from unittest.mock import MagicMock

from tasks.mirror import mirror as mirror_mod


def _make_bare_mirror() -> mirror_mod.Mirror:
    m = object.__new__(mirror_mod.Mirror)
    m.logger = mirror_mod.log
    m.team_order = 1
    m.team_number = 1
    m.system = "poise"
    m.hard_mode = False
    m.hard_reward_eligible = False
    m.re_formation_each_floor = False
    m.normal_to_hard_floor = 0
    m.use_custom_theme_pack_weight = False
    m.find_road_total_time = 0
    m.battle_total_time = 0
    m.shop_total_time = 0
    m.event_total_time = 0
    m.event_times = 0
    m.floor = 0
    m.theme_pack_timing_start_count = 0
    m.current_floor_start_time = None
    m.current_floor_time_complete = False
    m.floor_detect_failed = False
    m.LOOP_COUNT = 250
    m.pass_coins = None
    m.bequest_from_the_previous_game = False
    m.defense_for_solo = False
    m.defense_for_solo_state = None
    m.solo_formation_attempts = 0
    m.first_battle = True
    m.start_time = time.time()
    m.observe_bbox = (0, 0, 100, 100)
    m.mirror_map = SimpleNamespace(hard_mode=False, refresh_floor=lambda *_a, **_kw: None)
    return m


def _patch_common_mirror_env(monkeypatch, fake_auto: MagicMock) -> None:
    monkeypatch.setattr(mirror_mod, "auto", fake_auto)
    monkeypatch.setattr(mirror_mod, "sleep", lambda *_: None)
    monkeypatch.setattr(mirror_mod.time, "sleep", lambda *_: None)
    monkeypatch.setattr(mirror_mod, "retry", lambda: True)
    monkeypatch.setattr(mirror_mod, "make_enkephalin_module", lambda *_a, **_kw: None)
    monkeypatch.setattr(mirror_mod.ImageUtils, "load_image", lambda *_a, **_kw: object())
    monkeypatch.setattr(mirror_mod.ImageUtils, "get_bbox", lambda *_a, **_kw: (0, 0, 100, 100))
    monkeypatch.setattr(mirror_mod.battle, "reached_defeat_limit", lambda *_a, **_kw: False)
    monkeypatch.setattr(mirror_mod.battle, "identify_keyword_turn", False)
    monkeypatch.setattr(mirror_mod.cfg, "floor_3_exit", False)
    monkeypatch.setattr(mirror_mod.cfg, "no_weekly_bonuses", False)
    monkeypatch.setattr(mirror_mod.cfg, "hard_mirror_single_bonuses", False)
    monkeypatch.setattr(mirror_mod.cfg, "save_rewards", False)


def test_run_does_not_click_drive_on_startup_and_guards_observe_ego_gift(monkeypatch) -> None:
    """启动检测主页不误点 Drive；楼层 > 0 时单锚点 burn.png 不会误触发观测饰品或清空楼层计时。"""
    m = _make_bare_mirror()
    m.floor = 3
    floor_start = time.time() - 30.0
    m.current_floor_start_time = floor_start
    m.current_floor_time_complete = True

    observe_calls = {"n": 0}
    m.select_observe_ego_gift = lambda: observe_calls.__setitem__("n", observe_calls["n"] + 1)

    fake_auto = MagicMock()
    fake_auto.take_screenshot.return_value = object()
    fake_auto.find_text_element.return_value = False
    fake_auto.find_language_text.return_value = False

    state = {"phase": "startup", "road_iter": 0, "claim_iter": 0}
    startup_drive_clicks: list[str] = []

    def find_element(target, **_kw):
        if state["phase"] == "startup":
            if target == "home/drive_assets.png":
                state["phase"] = "road"
                return (1400, 900)
            return None
        if state["phase"] == "road":
            if target == "mirror/road_to_mir/observe_ego_gift/burn.png":
                # 仅单锚点 burn.png 误匹配（bleed.png 为 None），且处于第 3 层
                return (100, 100)
            if target == "mirror/claim_reward/use_enkephalin_assets.png" and state["road_iter"] >= 2:
                state["phase"] = "claim"
                return (960, 700)
            return None
        if state["phase"] == "claim":
            if target == "mirror/claim_reward/complete_mirror_100%_assets.png":
                return (500, 300)
            if target == "home/drive_assets.png" and state["claim_iter"] >= 1:
                return (1400, 900)
            return None
        return None

    def click_element(target, **_kw):
        if state["phase"] == "startup" and target == "home/drive_assets.png":
            startup_drive_clicks.append(target)
        if state["phase"] == "claim" and target == "mirror/claim_reward/use_enkephalin_assets.png":
            state["claim_iter"] += 1
            return True
        return False

    def mouse_click_blank(*_a, **_kw):
        state["road_iter"] += 1

    fake_auto.find_element.side_effect = find_element
    fake_auto.click_element.side_effect = click_element
    fake_auto.mouse_click_blank.side_effect = mouse_click_blank

    _patch_common_mirror_env(monkeypatch, fake_auto)
    enk_calls = {"n": 0}
    monkeypatch.setattr(mirror_mod, "make_enkephalin_module", lambda: enk_calls.__setitem__("n", enk_calls["n"] + 1))

    assert m.run() is None or True
    assert startup_drive_clicks == []
    assert enk_calls["n"] == 1
    assert observe_calls["n"] == 0
    assert m.current_floor_start_time == floor_start


def test_reward_skips_ocr_until_popup_open_and_rejects_unclaimed_home_exit(monkeypatch) -> None:
    """领奖弹窗未展开时跳过经验 OCR（无误报 WARNING）；未实际领奖直接回主页应返回 False。"""
    m = _make_bare_mirror()
    ocr_extract_calls = {"n": 0}
    m._extract_pass_coins = lambda: ocr_extract_calls.__setitem__("n", ocr_extract_calls["n"] + 1)

    fake_auto = MagicMock()
    fake_auto.take_screenshot.return_value = object()
    fake_auto.find_text_element.return_value = False
    fake_auto.find_language_text.return_value = False

    phase = {"in_claim": False, "claim_clicks": 0}

    def find_element(target, **_kw):
        if not phase["in_claim"]:
            if target == "mirror/claim_reward/use_enkephalin_assets.png":
                phase["in_claim"] = True
                return (960, 700)
            return None
        if target == "mirror/claim_reward/complete_mirror_100%_assets.png":
            return (500, 300)
        # 领奖弹窗未展开（use_enkephalin_assets 返回 None），第二轮直接回到主界面
        if target == "home/drive_assets.png" and phase["claim_clicks"] >= 1:
            return (1400, 900)
        return None

    def click_element(target, **_kw):
        if phase["in_claim"] and target == "mirror/claim_reward/claim_rewards_assets.png":
            phase["claim_clicks"] += 1
            return True
        return False

    fake_auto.find_element.side_effect = find_element
    fake_auto.click_element.side_effect = click_element
    _patch_common_mirror_env(monkeypatch, fake_auto)

    result = m.run()
    assert phase["claim_clicks"] == 1
    assert ocr_extract_calls["n"] == 0
    assert result is False


def test_road_stall_probes_esc_and_recovers_before_250_frames(monkeypatch) -> None:
    """道中连续未知画面到达阈值后应先 ESC 试探、再触发 back_init_menu，而非硬耗完 250 帧。"""
    m = _make_bare_mirror()
    fake_auto = MagicMock()
    fake_auto.take_screenshot.return_value = object()
    fake_auto.find_text_element.return_value = False
    fake_auto.find_language_text.return_value = False

    recovered = {"n": 0}
    esc_presses = {"n": 0}
    in_claim = {"flag": False}

    def back_init():
        recovered["n"] += 1

    def key_press(k):
        if k == "esc":
            esc_presses["n"] += 1

    def find_element(target, **_kw):
        if recovered["n"] >= 1 and not in_claim["flag"]:
            if target == "mirror/claim_reward/use_enkephalin_assets.png":
                in_claim["flag"] = True
                return (960, 700)
        if in_claim["flag"]:
            if target == "mirror/claim_reward/complete_mirror_100%_assets.png":
                return (500, 300)
            if target == "home/drive_assets.png":
                return (1400, 900)
        return None

    fake_auto.find_element.side_effect = find_element
    fake_auto.click_element.return_value = False
    fake_auto.key_press.side_effect = key_press
    _patch_common_mirror_env(monkeypatch, fake_auto)
    monkeypatch.setattr(mirror_mod, "back_init_menu", back_init)

    m.run()

    assert esc_presses["n"] == 1
    assert recovered["n"] == 1
    assert fake_auto.mouse_click_blank.call_count == m.STALL_RECOVER_THRESHOLD
