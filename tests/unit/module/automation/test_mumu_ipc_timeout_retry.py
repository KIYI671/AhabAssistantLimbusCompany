from __future__ import annotations

import asyncio
import threading

import pytest

from module.automation.input_handlers.simulator import mumu_control as mumu_mod
from module.automation.input_handlers.simulator.mumu_control import MumuControl


def _make_bare_mumu() -> MumuControl:
    ctrl = object.__new__(MumuControl)
    ctrl._ev = asyncio.new_event_loop()
    ctrl._ev_lock = threading.RLock()
    return ctrl


def test_ev_run_sync_retries_once_on_transient_timeout(monkeypatch) -> None:
    """首次 IPC 超时后应按配置重试一次，重试成功则不向任务层冒泡中断。"""
    ctrl = _make_bare_mumu()
    monkeypatch.setattr(mumu_mod.time, "sleep", lambda *_: None)

    calls = {"n": 0}
    gate = threading.Event()

    def flaky_ipc() -> int:
        calls["n"] += 1
        if calls["n"] == 1:
            gate.wait(0.15)
        return 0

    try:
        assert ctrl.ev_run_sync(flaky_ipc, timeout=0.05, retries=1) == 0
        assert calls["n"] == 2
    finally:
        gate.set()
        ctrl._ev.close()


def test_ev_run_sync_raises_after_retries_exhausted(monkeypatch) -> None:
    """连续超时耗尽重试次数后仍向上抛出 TimeoutError。"""
    ctrl = _make_bare_mumu()
    monkeypatch.setattr(mumu_mod.time, "sleep", lambda *_: None)

    calls = {"n": 0}
    gate = threading.Event()

    def always_slow_ipc() -> int:
        calls["n"] += 1
        gate.wait(0.2)
        return 0

    try:
        with pytest.raises((asyncio.TimeoutError, TimeoutError)):
            ctrl.ev_run_sync(always_slow_ipc, timeout=0.03, retries=1)
        assert calls["n"] == 2
    finally:
        gate.set()
        ctrl._ev.close()


def test_ipc_default_timeout_and_retry_constants() -> None:
    assert MumuControl._IPC_CALL_TIMEOUT >= 3.0
    assert MumuControl._IPC_TIMEOUT_RETRIES == 1
