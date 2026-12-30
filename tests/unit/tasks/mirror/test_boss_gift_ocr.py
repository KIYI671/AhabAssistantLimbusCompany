from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

from module.automation import automation as auto_mod
from tasks.mirror import mirror as mirror_mod


def _make_automation_with_en(monkeypatch) -> auto_mod.Automation:
    instance = object.__new__(auto_mod.Automation)
    monkeypatch.setattr(auto_mod.path_manager, "current_language", "en")
    return instance


def test_match_language_text_in_ocr_requires_all_terms_for_white_gossypium(monkeypatch) -> None:
    """英文卡片仅含 white（非白棉花）时，all_text=True 不应误判为白棉花。"""
    instance = _make_automation_with_en(monkeypatch)

    non_gossypium_ocr = {
        "White Orchid": [100, 120],
        "Owned": [110, 180],
    }
    gossypium_ocr = {
        "White": [100, 120],
        "Gossypium": [100, 150],
    }

    assert (
        instance.match_language_text_in_ocr(non_gossypium_ocr, "白棉花", ["white", "gossypium"], all_text=True)
        is False
    )
    assert instance.match_language_text_in_ocr(non_gossypium_ocr, "已持有", "Owned") == [110, 180]
    assert instance.match_language_text_in_ocr(gossypium_ocr, "白棉花", ["white", "gossypium"], all_text=True) is True


def test_acquire_ego_gift_merges_ocr_per_card_and_does_not_skip_white_only_card(monkeypatch) -> None:
    """2 选 1 场景下：每张卡仅执行 1 次 OCR；仅含 White 的普通饰品不被误判跳过，真正的 White Gossypium 才跳过。"""
    monkeypatch.setattr(mirror_mod, "sleep", lambda *_: None)
    monkeypatch.setattr(mirror_mod.time, "sleep", lambda *_: None)
    monkeypatch.setattr(mirror_mod, "retry", lambda: True)
    monkeypatch.setattr(mirror_mod.cfg, "set_win_size", 1080)
    monkeypatch.setattr(mirror_mod.cfg, "not_skip_whitegossypium", False)

    real_auto = _make_automation_with_en(monkeypatch)
    fake_auto = MagicMock()
    fake_auto.take_screenshot.return_value = object()
    fake_auto.match_language_text_in_ocr.side_effect = real_auto.match_language_text_in_ocr

    ocr_cards = iter(
        [
            {"White": (10, 10), "Gossypium": (10, 30)},  # 卡 1：真正的白棉花 -> 必须跳过
            {"White Orchid": (20, 10), "Owned": (20, 30)},  # 卡 2：仅含 White -> 不得误跳过
        ]
    )
    ocr_calls = {"n": 0}

    def run_ocr(*_a, **_kw):
        ocr_calls["n"] += 1
        return next(ocr_cards)

    fake_auto._run_ocr_for_text.side_effect = run_ocr

    def find_element(target, **_kw):
        if target == "mirror/road_in_mir/acquire_ego_gift_card.png":
            return [(500, 500), (1100, 500)]
        return None

    fake_auto.find_element.side_effect = find_element
    fake_auto.click_element.side_effect = lambda target, **_kw: target == "mirror/road_in_mir/acquire_ego_gift_select_assets.png"
    monkeypatch.setattr(mirror_mod, "auto", fake_auto)

    m = object.__new__(mirror_mod.Mirror)
    m.system = "poise"
    m.second_system = False
    m.second_system_select = 0
    m.second_system_setting = 0
    m.shop = SimpleNamespace(fuse_IV=False)

    m.acquire_ego_gift()

    # 两张卡合计只执行 2 次 OCR（原实现至少 3~4 次）
    assert ocr_calls["n"] == 2
    # 选中了第 2 张卡（White Orchid），跳过了第 1 张白棉花
    fake_auto.mouse_click.assert_called_once_with(1100, 500)
