# coding: utf-8
"""桌面分身任务完成后自动注销的回归测试。"""

import sys
import types

import pytest

from utils.desktop_twin_auto_logoff import auto_logoff_after_completion, should_auto_logoff
from utils.windows_session import SessionIdentity


def _install_fake_context(monkeypatch, session_id, logon_time=123):
    """装一个假的启动会话上下文。context 为 None 表示没有上下文。"""
    context = (
        None
        if session_id is None
        else types.SimpleNamespace(session=SessionIdentity(session_id, logon_time))
    )
    monkeypatch.setitem(
        sys.modules,
        "utils.desktop_twin",
        types.SimpleNamespace(
            SessionContext=types.SimpleNamespace(from_environment=lambda: context)
        ),
    )
    return context


def _install_fake_session_info(monkeypatch, logon_time=123):
    """WTS 查询返回指定 logon_time 的会话身份。"""
    monkeypatch.setattr(
        "utils.windows_session.session_info",
        lambda sid: types.SimpleNamespace(identity=SessionIdentity(sid, logon_time)),
    )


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


def _install_fake_win32ts(monkeypatch, calls):
    monkeypatch.setitem(
        sys.modules,
        "win32ts",
        types.SimpleNamespace(
            WTSLogoffSession=lambda handle, sid, sync: calls.append((handle, sid, sync))
        ),
    )


@pytest.fixture
def auto_logoff_ready(monkeypatch):
    save_calls = []
    _install_fake_cfg(monkeypatch, enabled=True, save_calls=save_calls)
    monkeypatch.setattr("utils.desktop_twin_env.in_desktop_twin", lambda: True)
    monkeypatch.setattr(
        "module.system_actions.completion_actions_suspended", lambda: False
    )
    calls = []
    _install_fake_win32ts(monkeypatch, calls)
    return save_calls, calls


def test_auto_logoff_saves_then_logoffs_owned_session(monkeypatch, auto_logoff_ready):
    save_calls, calls = auto_logoff_ready
    _install_fake_context(monkeypatch, session_id=7, logon_time=123)
    monkeypatch.setattr("utils.windows_session.process_session_id", lambda: 7)
    _install_fake_session_info(monkeypatch, logon_time=123)

    assert auto_logoff_after_completion() is True
    # 必须先立即写盘再注销，保证统计落盘
    assert save_calls == [True]
    assert calls == [(None, 7, False)]


def test_auto_logoff_refuses_when_session_id_differs(monkeypatch, auto_logoff_ready):
    """当前会话不是启动时校验过的子会话（例如主桌面），必须拒绝。"""
    save_calls, calls = auto_logoff_ready
    _install_fake_context(monkeypatch, session_id=7, logon_time=123)
    monkeypatch.setattr("utils.windows_session.process_session_id", lambda: 1)
    _install_fake_session_info(monkeypatch, logon_time=123)

    assert auto_logoff_after_completion() is False
    assert calls == []
    assert save_calls == []


def test_auto_logoff_refuses_when_logon_time_differs(monkeypatch, auto_logoff_ready):
    """会话 ID 被系统复用（logon_time 变了）必须拒绝，防止误注销别的会话。"""
    save_calls, calls = auto_logoff_ready
    _install_fake_context(monkeypatch, session_id=7, logon_time=123)
    monkeypatch.setattr("utils.windows_session.process_session_id", lambda: 7)
    _install_fake_session_info(monkeypatch, logon_time=999)

    assert auto_logoff_after_completion() is False
    assert calls == []
    assert save_calls == []


def test_auto_logoff_refuses_without_context(monkeypatch, auto_logoff_ready):
    """没有启动上下文时不盲注销。"""
    save_calls, calls = auto_logoff_ready
    _install_fake_context(monkeypatch, session_id=None)
    monkeypatch.setattr("utils.windows_session.process_session_id", lambda: 7)

    assert auto_logoff_after_completion() is False
    assert calls == []
    assert save_calls == []
