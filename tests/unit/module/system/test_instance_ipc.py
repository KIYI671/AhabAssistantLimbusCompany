from __future__ import annotations

import os
import pickle
import threading
import time
from multiprocessing.connection import Client
from pathlib import Path

import module.system.instance_ipc as instance_ipc
from module.system.instance_ipc import (
    InstanceArgsBuffer,
    bind_instance_listener,
    get_instance_ipc_config,
    resolve_install_dir,
    send_args_to_existing_instance,
    serve_instance_listener,
)


def test_same_dir_forwarding_survives_client_drop_and_ignores_pickle(tmp_path: Path):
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
        # Abrupt disconnect before sending data must not terminate the accept loop.
        with Client(address, family=family, authkey=None):
            pass

        # Raw pickle payload must never be unpickled or kill the listener.
        side_effect: list[str] = []

        class Probe:
            def __reduce__(self):
                return (side_effect.append, ("executed",))

        with Client(address, family=family, authkey=None) as raw_conn:
            raw_conn.send_bytes(pickle.dumps(Probe()))

        # Empty argv (double-click to restore tray window) and normal CLI args both arrive.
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


def test_unaccepted_listener_times_out_instead_of_hanging(tmp_path: Path):
    install_dir = tmp_path / "stalled"
    install_dir.mkdir()
    address, family = get_instance_ipc_config(install_dir)
    listener = bind_instance_listener(address, family=family)
    try:
        for _ in range(2):
            started = time.monotonic()
            assert send_args_to_existing_instance(address, ["start"], family=family, timeout=0.15) is False
            assert time.monotonic() - started < 1.0
    finally:
        listener.close()


def test_windows_sessions_and_install_dirs_stay_isolated(tmp_path: Path):
    assert resolve_install_dir() == Path(instance_ipc.__file__).resolve().parents[2]

    dir_a = tmp_path / "InstallA"
    dir_b = tmp_path / "InstallB"
    dir_a.mkdir()
    dir_b.mkdir()
    assert get_instance_ipc_config(dir_a)[0] != get_instance_ipc_config(dir_b)[0]

    if os.name != "nt":
        return

    addr_s1, fam_s1 = get_instance_ipc_config(dir_a, session_id=1)
    addr_s2, fam_s2 = get_instance_ipc_config(dir_a, session_id=2)
    assert addr_s1 != addr_s2

    recv_1: list[list[str]] = []
    recv_2: list[list[str]] = []
    done_1, done_2 = threading.Event(), threading.Event()
    stop_1, stop_2 = threading.Event(), threading.Event()
    l1 = bind_instance_listener(addr_s1, family=fam_s1)
    l2 = bind_instance_listener(addr_s2, family=fam_s2)
    t1 = threading.Thread(
        target=serve_instance_listener,
        args=(l1, lambda a: (recv_1.append(a), done_1.set())),
        kwargs={"stop_event": stop_1},
        daemon=True,
    )
    t2 = threading.Thread(
        target=serve_instance_listener,
        args=(l2, lambda a: (recv_2.append(a), done_2.set())),
        kwargs={"stop_event": stop_2},
        daemon=True,
    )
    t1.start()
    t2.start()
    try:
        assert send_args_to_existing_instance(addr_s1, ["s1"], family=fam_s1) is True
        assert send_args_to_existing_instance(addr_s2, ["s2"], family=fam_s2) is True
        assert done_1.wait(timeout=3.0)
        assert done_2.wait(timeout=3.0)
        assert recv_1 == [["s1"]]
        assert recv_2 == [["s2"]]
    finally:
        stop_1.set()
        stop_2.set()
        send_args_to_existing_instance(addr_s1, [], family=fam_s1, timeout=0.3)
        send_args_to_existing_instance(addr_s2, [], family=fam_s2, timeout=0.3)
        t1.join(timeout=2.0)
        t2.join(timeout=2.0)
        l1.close()
        l2.close()


def test_args_buffer_replays_messages_received_before_ui_attaches():
    buffer = InstanceArgsBuffer()
    pending = ["start"]
    buffer.submit(pending)
    pending.append("mutated-by-caller")
    buffer.submit(["--exit", "5"])

    delivered: list[list[str]] = []
    buffer.attach(delivered.append)
    buffer.submit(["after-attach"])

    assert delivered == [["start"], ["--exit", "5"], ["after-attach"]]
