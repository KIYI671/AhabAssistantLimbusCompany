from __future__ import annotations

import os
import sys

import pytest


@pytest.fixture(scope="session")
def qapp():
    """惰性创建离屏 QApplication，纯无头测试不触发 PySide6 导入。"""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture
def fail_on_qt_slot_errors(monkeypatch: pytest.MonkeyPatch):
    """按需拦截 PySide6 槽函数进入 excepthook / unraisablehook 的异常。"""
    caught: list[BaseException] = []
    monkeypatch.setattr(sys, "excepthook", lambda _t, exc, _tb: caught.append(exc))
    monkeypatch.setattr(sys, "unraisablehook", lambda args: caught.append(args.exc_value))
    yield
    assert caught == []
