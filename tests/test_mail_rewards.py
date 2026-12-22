from unittest.mock import Mock, call

import pytest
from PIL import Image, ImageDraw

from module.automation import Automation
from tasks.daily import get_prize

ENTRY = (2240, 249)
CLOSE = (1554, 1104)
MAIL = "home/mail_assets.png"
CLAIM = "mail/claim_all_assets.png"
CONFIRM = "mail/get_mail_prize_confirm.png"
EXIT = "mail/close_assets.png"


@pytest.fixture
def game(monkeypatch):
    # 所有截图、输入、联网重试和超时恢复均隔离，不调用游戏客户端。
    auto = Mock()
    auto.get_restore_time.return_value = 0
    auto.mouse_action_with_pos.return_value = True
    auto.find_regions_by_color.return_value = [(2294, 191, 2018)]
    auto.visible = {MAIL: ENTRY}
    auto.find_element.side_effect = lambda target, **kwargs: auto.visible.get(target)
    auto.click_element.side_effect = lambda target: target in auto.visible
    monkeypatch.setattr(get_prize, "auto", auto)
    monkeypatch.setattr(get_prize, "sleep", Mock())
    monkeypatch.setattr(get_prize, "retry", Mock(return_value=None))
    monkeypatch.setattr(get_prize, "check_times", Mock(side_effect=[False] * 6 + [True]))
    monkeypatch.setattr(get_prize.path_manager, "current_theme", "default")
    return auto


@pytest.mark.parametrize("badge", ["default", "dark", "announcement_only"])
def test_mail_badge_region(game, badge):
    image = Image.new("RGB", (1280, 720))
    draw = ImageDraw.Draw(image)
    draw.rectangle((1050, 86, 1085, 104), fill=(137, 4, 0))  # 相邻公告的红标
    if badge == "default":
        draw.rectangle((1130, 87, 1163, 103), fill=(137, 4, 0))
    elif badge == "dark":
        draw.polygon([(1146, 87), (1158, 99), (1146, 111), (1134, 99)], fill=(167, 12, 2))
    game.screenshot = image
    game.take_screenshot.side_effect = [None, image]
    game.find_regions_by_color = Automation.find_regions_by_color.__get__(game)

    result = get_prize.get_mail_prize()

    assert game.take_screenshot.call_args_list == [call(gray=False), call(gray=False)]
    assert game.screenshot.mode == "L"
    if badge == "announcement_only":
        assert result is True
        game.mouse_action_with_pos.assert_not_called()
        game.click_element.assert_not_called()
    else:
        # 后续截图一直停留在主页也不能重复打开。
        assert result is False
        game.mouse_action_with_pos.assert_called_once_with(ENTRY, offset=False)


def test_skip_only_on_valid_home_frame(game):
    game.find_regions_by_color.side_effect = [None, [], []]
    frames = iter([{}, {}, {MAIL: ENTRY}])
    get_prize.retry.side_effect = lambda: setattr(game, "visible", next(frames))
    assert get_prize.get_mail_prize() is True
    assert game.find_regions_by_color.call_count == 3
    game.mouse_action_with_pos.assert_not_called()
    game.click_element.assert_not_called()


def test_no_badge_never_triggers_claim(game):
    game.visible = {CLAIM: True, MAIL: ENTRY}
    game.find_regions_by_color.return_value = []
    assert get_prize.get_mail_prize() is True
    game.mouse_action_with_pos.assert_not_called()
    game.click_element.assert_not_called()


def test_capture_failure_returns_to_timeout_check(game):
    game.take_screenshot.side_effect = [None, None]
    game.find_regions_by_color = Automation.find_regions_by_color.__get__(game)
    get_prize.check_times.side_effect = [False, False, True]
    assert get_prize.get_mail_prize() is False
    assert get_prize.check_times.call_count == 3
    game.mouse_action_with_pos.assert_not_called()


@pytest.mark.parametrize("theme", ["default", "dark"])
def test_claim_then_confirm_and_close(game, monkeypatch, theme):
    monkeypatch.setattr(get_prize.path_manager, "current_theme", theme)
    game.get_template_position.return_value = CLOSE
    frames = iter(
        [{MAIL: ENTRY}, {MAIL: ENTRY}, {CLAIM: True}, {CONFIRM: True}, {EXIT: CLOSE} if theme == "default" else {}]
    )
    get_prize.retry.side_effect = lambda: setattr(game, "visible", next(frames))

    assert get_prize.get_mail_prize() is True
    game.find_regions_by_color.assert_called_once()
    assert game.mouse_action_with_pos.call_args_list == [call(ENTRY, offset=False), call(CLOSE, offset=False)]
    game.find_element.assert_any_call(EXIT, model="normal", threshold=0.7)
    assert game.click_element.call_args_list == [call(CLAIM), call(CLAIM), call(CONFIRM)]
    if theme == "dark":
        game.get_template_position.assert_called_once_with(EXIT, "center")
    else:
        game.get_template_position.assert_not_called()


def test_open_mailbox_does_not_toggle_entry(game):
    game.visible[EXIT] = CLOSE
    assert get_prize.get_mail_prize() is True
    game.mouse_action_with_pos.assert_called_once_with(CLOSE, offset=False)


def test_waits_for_delayed_claim_button(game):
    frames = iter([{MAIL: ENTRY}, {EXIT: CLOSE}, {EXIT: CLOSE, CLAIM: True}, {EXIT: CLOSE}])
    get_prize.retry.side_effect = lambda: setattr(game, "visible", next(frames))

    assert get_prize.get_mail_prize() is True
    assert game.click_element.call_args_list == [call(CLAIM), call(CLAIM), call(CONFIRM)]
    assert game.mouse_action_with_pos.call_args_list == [call(ENTRY, offset=False), call(CLOSE, offset=False)]


def test_retry_failure_after_claim_stops_before_close(game):
    game.visible = {CLAIM: True}
    get_prize.retry.side_effect = [None, False]
    assert get_prize.get_mail_prize() is False
    game.click_element.assert_called_once_with(CLAIM)
    game.mouse_action_with_pos.assert_not_called()
