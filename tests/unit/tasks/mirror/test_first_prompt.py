from unittest.mock import Mock

import pytest

from tasks.mirror import mirror


class ReachedRecovery(Exception):
    pass


@pytest.fixture
def run_mirror(monkeypatch):
    auto = Mock()
    auto.click_element.return_value = False
    auto.find_text_element.return_value = False
    auto.find_language_text.return_value = False
    auto.take_screenshot.side_effect = [object()] * 4  # 多读一帧就让测试失败，防止无限循环
    monkeypatch.setattr(mirror, "auto", auto)
    monkeypatch.setattr(mirror, "retry", lambda: True)
    monkeypatch.setattr(mirror, "ImageUtils", Mock())
    monkeypatch.setattr(mirror, "battle", Mock(identify_keyword_turn=False))
    mirror.battle.reached_defeat_limit.return_value = False
    monkeypatch.setattr(mirror, "cfg", Mock(floor_3_exit=False))
    monkeypatch.setattr(mirror, "back_init_menu", Mock(side_effect=ReachedRecovery))
    run = object.__new__(mirror.Mirror)
    run.LOOP_COUNT = 2
    run.current_floor_start_time = None
    run.defense_for_solo_state = None
    return run


def test_prompt_without_back_button_reaches_recovery(run_mirror):
    auto = mirror.auto
    auto.find_element.side_effect = lambda target, **kwargs: target == "home/first_prompt_assets.png"

    with pytest.raises(ReachedRecovery):
        run_mirror.run()

    assert auto.take_screenshot.call_count == 3
    auto.mouse_click.assert_not_called()
    auto.mouse_click_blank.assert_not_called()


@pytest.mark.parametrize("button", ["home/back_assets.png", "home/back2_assets.png"])
def test_prompt_back_button_appears_on_next_frame(run_mirror, button):
    auto = mirror.auto

    def find(target, **kwargs):
        if target == "home/first_prompt_assets.png":
            return True
        if target == button and auto.take_screenshot.call_count == 2:
            return (80, 60)
        return False

    auto.find_element.side_effect = find
    with pytest.raises(ReachedRecovery):
        run_mirror.run()

    auto.mouse_click.assert_called_once_with(80, 60)
    assert auto.take_screenshot.call_count == 4
    auto.mouse_click_blank.assert_not_called()


def test_unknown_screen_still_clicks_blank(run_mirror):
    mirror.auto.find_element.return_value = False
    with pytest.raises(ReachedRecovery):
        run_mirror.run()

    assert mirror.auto.mouse_click_blank.call_count == 3
