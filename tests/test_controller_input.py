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
