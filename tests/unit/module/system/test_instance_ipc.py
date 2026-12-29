from __future__ import annotations

import os
import pickle
import threading
from multiprocessing.connection import Client
from pathlib import Path

import pytest

from module.system.instance_ipc import (
    bind_instance_listener,
    get_instance_ipc_config,
    send_args_to_existing_instance,
    serve_instance_listener,
)


def test_same_dir_forwarding_survives_client_drop_and_ignores_pickle(tmp_path: Path) -> None:
    install_dir = tmp_path / "app"
    install_dir.mkdir()
    address, family = get_instance_ipc_config(install_dir)

    assert send_args_to_existing_instance(address, ["start"], family=family, timeout=0.2) is False

    received: list[list[str]] = []
    done = threading.Event()

    def on_args(args: list[str]) -> None:
        received.append(args)
        if len(received) >= 2:
            done.set()

    listener = bind_instance_listener(address, family=family)
    stop_event = threading.Event()
    thread = threading.Thread(
        target=serve_instance_listener,
        args=(listener, on_args),
        kwargs={"stop_event": stop_event},
        daemon=True,
    )
    thread.start()
    try:
        # 客户端未发数据直接断开时，监听循环不能退出。
        with Client(address, family=family, authkey=None):
            pass

        # 原始 pickle 载荷不能被反序列化，也不能打崩监听线程。
        side_effect: list[str] = []

        class Probe:
            def __reduce__(self):
                return (side_effect.append, ("executed",))

        with Client(address, family=family, authkey=None) as raw_conn:
            raw_conn.send_bytes(pickle.dumps(Probe()))

        # 空参数（双击唤起托盘窗口）与正常 CLI 参数都必须到达。
        assert send_args_to_existing_instance(address, [], family=family) is True
        assert send_args_to_existing_instance(address, ["start", "--exit", "5"], family=family) is True
        assert done.wait(timeout=3.0)
        assert side_effect == []
        assert received == [[], ["start", "--exit", "5"]]
    finally:
        stop_event.set()
        send_args_to_existing_instance(address, [], family=family, timeout=0.3)
        thread.join(timeout=2.0)
        listener.close()


def test_unaccepted_listener_returns_false_and_dirs_stay_isolated(tmp_path: Path) -> None:
    dir_a, dir_b = tmp_path / "InstallA", tmp_path / "InstallB"
    dir_a.mkdir()
    dir_b.mkdir()
    addr_a, fam_a = get_instance_ipc_config(dir_a)
    addr_b, _ = get_instance_ipc_config(dir_b)
    assert addr_a != addr_b

    listener = bind_instance_listener(addr_a, family=fam_a)
    try:
        assert send_args_to_existing_instance(addr_a, ["start"], family=fam_a, timeout=0.15) is False
    finally:
        listener.close()


@pytest.mark.skipif(os.name != "nt", reason="Windows named pipes require per-session isolation")
def test_windows_named_pipe_isolates_sessions(tmp_path: Path) -> None:
    install_dir = tmp_path / "InstallA"
    install_dir.mkdir()
    addr_s1, fam_s1 = get_instance_ipc_config(install_dir, session_id=1)
    addr_s2, fam_s2 = get_instance_ipc_config(install_dir, session_id=2)
    assert fam_s1 == fam_s2 == "AF_PIPE"
    assert addr_s1 != addr_s2
