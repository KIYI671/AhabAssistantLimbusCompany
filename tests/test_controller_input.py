import logging

import pytest

from module.controller import input as input_module
from module.controller.input import AbstractInput


def test_pause_logs_once_and_records_when_input_resumed(monkeypatch, caplog):
    handler = AbstractInput()
    handler.is_pause = True
    sleeps = []

    def sleep_until_user_resumes(seconds):
        sleeps.append(seconds)
        if len(sleeps) == 3:
            handler.is_pause = False

    monkeypatch.setattr(input_module, "sleep", sleep_until_user_resumes)
    monkeypatch.setattr(input_module, "time", lambda: 1234.5)

    with caplog.at_level(logging.INFO, logger="AALC"):
        handler.wait_pause()

    assert [record.getMessage() for record in caplog.records] == ["AALC 已暂停"]
    assert sleeps == [1, 1, 1]
    assert handler.restore_time == 1234.5


def test_wait_pause_returns_at_once_when_not_paused(monkeypatch, caplog):
    handler = AbstractInput()
    monkeypatch.setattr(input_module, "sleep", lambda seconds: pytest.fail("不应等待"))

    with caplog.at_level(logging.INFO, logger="AALC"):
        handler.wait_pause()

    assert caplog.records == []
    assert handler.restore_time is None


def test_pause_button_pauses_then_resumes(caplog):
    handler = AbstractInput()

    with caplog.at_level(logging.INFO, logger="AALC"):
        handler.set_pause()
        paused_after_first_press = handler.is_pause
        handler.set_pause()

    assert paused_after_first_press is True
    assert handler.is_pause is False
    assert [record.getMessage() for record in caplog.records] == ["操作将在下一次点击时暂停", "继续操作"]


class ScrollRecordingInput(AbstractInput):
    def __init__(self) -> None:
        super().__init__()
        self.scrolls = []

    def mouse_swipe_for_scroll(self, x, y, duration=0.3, dx=0, dy=0, move_back=True) -> None:
        self.scrolls.append((x, y, duration, dx, dy, move_back))


def test_team_list_scroll_falls_back_to_the_backends_list_scroll():
    handler = ScrollRecordingInput()

    handler.mouse_swipe_for_team_scroll(400, 500, dy=-300)

    assert handler.scrolls == [(400, 500, 0.3, 0, -300, True)]


class ClickOnlyInput(AbstractInput):
    def mouse_click(self, x, y, times=1, move_back=False) -> bool:
        return True


@pytest.mark.parametrize(
    ("method", "args"),
    [
        ("mouse_click_blank", ()),
        ("mouse_drag", (1, 1)),
        ("mouse_swipe_for_scroll", (1, 1)),
        ("mouse_swipe_for_team_scroll", (1, 1)),
        ("mouse_drag_down", (1, 1)),
        ("mouse_drag_link", ([(1, 1), (2, 2)],)),
        ("mouse_scroll", ()),
        ("mouse_to_blank", ()),
        ("key_press", ("esc",)),
        ("input_text", ("abc",)),
    ],
)
def test_input_a_backend_lacks_raises_not_implemented(method, args):
    with pytest.raises(NotImplementedError, match="ClickOnlyInput"):
        getattr(ClickOnlyInput(), method)(*args)


def test_placeholder_input_before_backend_connects_raises_not_implemented():
    with pytest.raises(NotImplementedError, match=r"AbstractInput\.mouse_click"):
        AbstractInput().mouse_click(1, 1)
