# coding: utf-8
"""桌面分身任务完成后自动注销的回归测试。"""

import sys
import types

import pytest

from utils.desktop_twin_auto_logoff import auto_logoff_after_completion, should_auto_logoff


def test_should_auto_logoff_requires_all_conditions():
    # 只有「分身环境 + 开关开 + 无排队任务」三个条件全满足才注销
    assert should_auto_logoff(in_twin=True, enabled=True, completion_suspended=False)
    assert not should_auto_logoff(in_twin=False, enabled=True, completion_suspended=False)
    assert not should_auto_logoff(in_twin=True, enabled=False, completion_suspended=False)
    assert not should_auto_logoff(in_twin=True, enabled=True, completion_suspended=True)


def _install_fake_cfg(monkeypatch, *, enabled, save_calls):
    """装一个假 cfg，记录 save(instant=True) 是否被调用。"""
    fake_cfg = types.SimpleNamespace(
        get_value=lambda key, default=None: (
            enabled if key == "desktop_twin_auto_logoff" else default
        ),
        save=lambda instant=False: save_calls.append(instant),
    )
    monkeypatch.setitem(sys.modules, "module.config", types.SimpleNamespace(cfg=fake_cfg))
    return fake_cfg


@pytest.mark.parametrize("in_twin,enabled", [(False, True), (True, False), (False, False)])
def test_auto_logoff_skips_when_not_applicable(monkeypatch, in_twin, enabled):
    save_calls = []
    _install_fake_cfg(monkeypatch, enabled=enabled, save_calls=save_calls)

    monkeypatch.setattr("utils.desktop_twin_env.in_desktop_twin", lambda: in_twin)

    called = {"logoff": False}
    monkeypatch.setitem(
        sys.modules,
        "win32ts",
        types.SimpleNamespace(WTSLogoffSession=lambda *a: called.__setitem__("logoff", True)),
    )

    assert auto_logoff_after_completion() is False
    assert called["logoff"] is False
    assert save_calls == []  # 不该写盘


def test_auto_logoff_skips_when_tasks_queued(monkeypatch):
    save_calls = []
    _install_fake_cfg(monkeypatch, enabled=True, save_calls=save_calls)
    monkeypatch.setattr("utils.desktop_twin_env.in_desktop_twin", lambda: True)
    monkeypatch.setattr(
        "module.system_actions.completion_actions_suspended", lambda: True
    )

    called = {"logoff": False}
    monkeypatch.setitem(
        sys.modules,
        "win32ts",
        types.SimpleNamespace(WTSLogoffSession=lambda *a: called.__setitem__("logoff", True)),
    )

    assert auto_logoff_after_completion() is False
    assert called["logoff"] is False
    assert save_calls == []


def test_auto_logoff_saves_then_logoffs_child_session(monkeypatch):
    save_calls = []
    _install_fake_cfg(monkeypatch, enabled=True, save_calls=save_calls)
    monkeypatch.setattr("utils.desktop_twin_env.in_desktop_twin", lambda: True)
    monkeypatch.setattr(
        "module.system_actions.completion_actions_suspended", lambda: False
    )
    monkeypatch.setattr(
        "utils.windows_session.process_session_id", lambda: 7
    )
    monkeypatch.setattr(
        "utils.windows_session.child_session_id", lambda: 7
    )

    calls = []
    monkeypatch.setitem(
        sys.modules,
        "win32ts",
        types.SimpleNamespace(
            WTSLogoffSession=lambda handle, sid, sync: calls.append((handle, sid, sync))
        ),
    )

    assert auto_logoff_after_completion() is True
    # 必须先立即写盘再注销，保证统计落盘
    assert save_calls == [True]
    assert calls == [(None, 7, False)]


def test_auto_logoff_refuses_when_session_is_not_child(monkeypatch):
    """主桌面会话绝不能被注销：当前会话 != 子会话时必须拒绝。"""
    save_calls = []
    _install_fake_cfg(monkeypatch, enabled=True, save_calls=save_calls)
    monkeypatch.setattr("utils.desktop_twin_env.in_desktop_twin", lambda: True)
    monkeypatch.setattr(
        "module.system_actions.completion_actions_suspended", lambda: False
    )
    monkeypatch.setattr(
        "utils.windows_session.process_session_id", lambda: 1
    )
    monkeypatch.setattr(
        "utils.windows_session.child_session_id", lambda: 7
    )

    called = {"logoff": False}
    monkeypatch.setitem(
        sys.modules,
        "win32ts",
        types.SimpleNamespace(WTSLogoffSession=lambda *a: called.__setitem__("logoff", True)),
    )

    assert auto_logoff_after_completion() is False
    assert called["logoff"] is False
    assert save_calls == []  # 校验失败时不写盘
