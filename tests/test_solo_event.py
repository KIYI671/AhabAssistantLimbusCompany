from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from tasks.mirror import mirror


def run_event(monkeypatch, *, texts=(), options=(), unknown=False, solo=True, frames=1):
    auto = mirror.auto
    monkeypatch.setattr(mirror, "retry", lambda: True)
    monkeypatch.setattr(auto, "take_screenshot", lambda: True)
    monkeypatch.setattr(auto, "model", auto.model)
    monkeypatch.setattr(auto, "screenshot", SimpleNamespace(size=(1920, 1080)))
    monkeypatch.setattr(auto, "_run_ocr_for_text", lambda **kw: {t: [240, 300] for t in texts})
    clicked = []
    monkeypatch.setattr(auto, "mouse_click", lambda x, y: clicked.append((x, y)))
    first = "event/select_first_option_assets.png"
    remaining = iter([False] * frames + [True])

    def find(target, **kwargs):
        if target == "battle/turn_assets.png":
            return next(remaining)
        if target == "event/unknown_event.png":
            return unknown
        if target == first:
            if kwargs.get("find_type") == "image_with_multiple_targets":
                return options
            return options[0] if options else False
        return target == "event/choices_assets.png"

    monkeypatch.setattr(auto, "find_element", find)
    click = Mock(side_effect=lambda target, **kwargs: target == first)
    monkeypatch.setattr(auto, "click_element", click)
    panel = SimpleNamespace(defense_for_solo=solo, event_times=0, event_total_time=0)
    mirror.Mirror.event_handling(panel)
    return clicked, [c.args[0] for c in click.call_args_list if c.args[0] == first]


@pytest.mark.parametrize("label", ["播放录音", "Play the recording."])
def test_recording_without_unknown_marker(monkeypatch, label):
    second = (1046, 520)
    clicks, defaults = run_event(monkeypatch, texts=[label], options=[second, (1046, 294)])
    assert clicks == [second]
    assert not defaults


@pytest.mark.parametrize("unknown", [False, (1300, 350)])
def test_never_click_only_unsafe_option(monkeypatch, unknown):
    assert run_event(monkeypatch, texts=["播放录音"], options=[(1046, 294)], unknown=unknown) == ([], [])


def test_solo_guard_precedes_retry_fallback(monkeypatch):
    first, second = (1046, 294), (1046, 520)
    clicks, defaults = run_event(monkeypatch, texts=["播放录音"], options=[first, second], frames=8)
    assert clicks == [second] * 8
    assert not defaults


def test_unknown_on_second_row(monkeypatch):
    first, second = (1046, 294), (1046, 520)
    assert run_event(monkeypatch, options=[second, first], unknown=(1300, 570)) == ([first], [])


def test_incomplete_choices_have_bounded_retries(monkeypatch):
    recover = Mock()
    monkeypatch.setattr(mirror, "back_init_menu", recover)
    assert run_event(monkeypatch, texts=["播放录音"], frames=40) == ([], [])
    recover.assert_called_once_with()


@pytest.mark.parametrize("solo, label", [(False, "播放录音"), (True, "普通事件")])
def test_normal_choice_unchanged(monkeypatch, solo, label):
    clicks, defaults = run_event(monkeypatch, texts=[label], options=[(1046, 294)], solo=solo)
    assert not clicks
    assert defaults == ["event/select_first_option_assets.png"]
