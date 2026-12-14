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
