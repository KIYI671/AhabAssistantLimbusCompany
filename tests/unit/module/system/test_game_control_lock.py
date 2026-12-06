from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

from module.system.game_control_lock import (
    acquire_game_control_lock,
    default_game_lock_path,
    game_lock_path_for_config,
    resolve_game_lock_path,
    sanitize_lock_serial,
)


def test_windows_lock_path_is_stable_across_per_session_temp_dirs(tmp_path: Path, monkeypatch):
    if os.name != "nt":
        return

    fake_local = tmp_path / "LocalAppData"
    temp_s1 = tmp_path / "Temp" / "1"
    temp_s2 = tmp_path / "Temp" / "2"
    temp_s1.mkdir(parents=True)
    temp_s2.mkdir(parents=True)

    monkeypatch.setenv("LOCALAPPDATA", str(fake_local))
    monkeypatch.setenv("TEMP", str(temp_s1))
    monkeypatch.setenv("TMP", str(temp_s1))
    path_s1 = default_game_lock_path()

    monkeypatch.setenv("TEMP", str(temp_s2))
    monkeypatch.setenv("TMP", str(temp_s2))
    path_s2 = default_game_lock_path()

    assert path_s1 == path_s2 == fake_local / "AALC" / "aalc_game_control.lock"

    lock_s1 = acquire_game_control_lock(path_s1)
    assert lock_s1 is not None
    try:
        assert acquire_game_control_lock(path_s2) is None
    finally:
        lock_s1.release()


def test_per_run_lock_objects_do_not_let_stale_release_unlock_new_run(tmp_path: Path):
    lock_file = tmp_path / "game.lock"

    run1_lock = acquire_game_control_lock(lock_file)
    assert run1_lock is not None
    run1_lock.release()

    run2_lock = acquire_game_control_lock(lock_file)
    assert run2_lock is not None
    try:
        # Delayed finished signal from run1 calling release() must not unlock run2.
        run1_lock.release()
        assert acquire_game_control_lock(lock_file) is None
    finally:
        run2_lock.release()


def test_cross_process_exclusion_and_os_release_on_process_kill(tmp_path: Path):
    lock_file = tmp_path / "cross_proc.lock"
    repo_root = str(Path(__file__).resolve().parents[4])

    holder_code = (
        "import sys, time; "
        f"sys.path.insert(0, {repo_root!r}); "
        "from module.system.game_control_lock import acquire_game_control_lock; "
        f"lock = acquire_game_control_lock({str(lock_file)!r}); "
        "assert lock is not None; "
        "print('LOCKED', flush=True); "
        "time.sleep(30)"
    )

    python_bin = getattr(sys, "_base_executable", sys.executable)
    proc = subprocess.Popen(
        [python_bin, "-c", holder_code],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert proc.stdout is not None
        assert proc.stdout.readline().strip() == "LOCKED"
        assert acquire_game_control_lock(lock_file) is None

        proc.kill()
        proc.wait(timeout=5)

        reacquired = acquire_game_control_lock(lock_file)
        assert reacquired is not None
        reacquired.release()
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5)


def test_different_emulator_serials_can_hold_locks_concurrently(tmp_path: Path):
    path_a = resolve_game_lock_path(simulator=True, serial="127.0.0.1:16384", lock_dir=tmp_path)
    path_b = resolve_game_lock_path(simulator=True, serial="127.0.0.1:16416", lock_dir=tmp_path)
    assert path_a != path_b

    lock_a = acquire_game_control_lock(path_a)
    lock_b = acquire_game_control_lock(path_b)
    assert lock_a is not None
    assert lock_b is not None
    try:
        assert acquire_game_control_lock(path_a) is None
        assert acquire_game_control_lock(path_b) is None
    finally:
        lock_b.release()
        lock_a.release()


def test_same_emulator_serial_is_mutually_exclusive(tmp_path: Path):
    path_1 = resolve_game_lock_path(simulator=True, serial="127.0.0.1:5555", lock_dir=tmp_path)
    path_2 = resolve_game_lock_path(simulator=True, serial=" 127.0.0.1:5555 ", lock_dir=tmp_path)
    assert path_1 == path_2

    first = acquire_game_control_lock(path_1)
    assert first is not None
    try:
        assert acquire_game_control_lock(path_2) is None
    finally:
        first.release()


def test_pc_mode_shares_single_lock_ignoring_serial(tmp_path: Path):
    path_a = resolve_game_lock_path(simulator=False, serial="127.0.0.1:16384", lock_dir=tmp_path)
    path_b = resolve_game_lock_path(simulator=False, serial="127.0.0.1:16416", lock_dir=tmp_path)
    emu_path = resolve_game_lock_path(simulator=True, serial="127.0.0.1:16384", lock_dir=tmp_path)

    assert path_a == path_b == tmp_path / "aalc_game_control.lock"
    assert path_a != emu_path

    pc_lock = acquire_game_control_lock(path_a)
    emu_lock = acquire_game_control_lock(emu_path)
    assert pc_lock is not None
    assert emu_lock is not None
    try:
        assert acquire_game_control_lock(path_b) is None
    finally:
        emu_lock.release()
        pc_lock.release()


def test_serial_sanitizing_produces_safe_collision_free_filenames(tmp_path: Path):
    unsafe_serials = [
        "127.0.0.1:16384",
        "[::1]:5555",
        "../../../etc/passwd",
        'emu\\bad:*?"<>|name',
        ":::",
        "   ",
        "x" * 120,
    ]
    safe_pattern = re.compile(r"^[a-z0-9][a-z0-9._-]*$")
    seen: dict[str, str] = {}

    for raw in unsafe_serials:
        sanitized = sanitize_lock_serial(raw)
        assert safe_pattern.fullmatch(sanitized), f"unsafe sanitized key: {sanitized!r}"
        assert ".." not in sanitized
        assert len(sanitized) <= 64
        lock_path = resolve_game_lock_path(simulator=True, serial=raw, lock_dir=tmp_path)
        assert lock_path.parent == tmp_path
        lock = acquire_game_control_lock(lock_path)
        assert lock is not None
        lock.release()
        seen[raw] = sanitized

    assert sanitize_lock_serial("a:b") != sanitize_lock_serial("a/b")
    assert seen["   "] == "default"


def test_game_lock_path_for_config_resolves_pc_mumu_bluestacks_and_generic_adb(tmp_path: Path):
    pc_cfg = SimpleNamespace(
        simulator=False,
        simulator_type=0,
        simulator_host="127.0.0.1",
        simulator_port=16384,
        mumu_instance_number=0,
        bluestacks_instance_name="",
    )
    assert game_lock_path_for_config(pc_cfg, lock_dir=tmp_path) == tmp_path / "aalc_game_control.lock"
    assert game_lock_path_for_config(SimpleNamespace(), lock_dir=tmp_path) == tmp_path / "aalc_game_control.lock"

    # MuMu: default (port=0, instance=-1), explicit port 16384, and instance=0 all map to 127.0.0.1:16384.
    mumu_default = SimpleNamespace(simulator=True, simulator_type=0, simulator_port=0, mumu_instance_number=-1)
    mumu_minimal = SimpleNamespace(simulator=True, simulator_type=0)
    mumu_port0 = SimpleNamespace(simulator=True, simulator_type=0, simulator_port=16384, mumu_instance_number=-1)
    mumu_idx0 = SimpleNamespace(simulator=True, simulator_type=0, simulator_port=0, mumu_instance_number=0)
    mumu_idx1 = SimpleNamespace(simulator=True, simulator_type=0, simulator_port=0, mumu_instance_number=1)
    mumu_port1 = SimpleNamespace(simulator=True, simulator_type=0, simulator_port=16416, mumu_instance_number=-1)
    mumu_below_base = SimpleNamespace(simulator=True, simulator_type=0, simulator_port=16352, mumu_instance_number=-1)
    mumu_nonstandard = SimpleNamespace(simulator=True, simulator_type=0, simulator_port=5555, mumu_instance_number=-1)
    mumu_bad_port = SimpleNamespace(simulator=True, simulator_type=0, simulator_port="bad", mumu_instance_number=1)

    p_mumu_0 = game_lock_path_for_config(mumu_default, lock_dir=tmp_path)
    assert game_lock_path_for_config(mumu_minimal, lock_dir=tmp_path) == p_mumu_0
    assert game_lock_path_for_config(mumu_port0, lock_dir=tmp_path) == p_mumu_0
    assert game_lock_path_for_config(mumu_idx0, lock_dir=tmp_path) == p_mumu_0
    assert game_lock_path_for_config(mumu_below_base, lock_dir=tmp_path) == p_mumu_0
    assert game_lock_path_for_config(mumu_nonstandard, lock_dir=tmp_path) == p_mumu_0

    p_mumu_1 = game_lock_path_for_config(mumu_idx1, lock_dir=tmp_path)
    assert game_lock_path_for_config(mumu_port1, lock_dir=tmp_path) == p_mumu_1
    assert game_lock_path_for_config(mumu_bad_port, lock_dir=tmp_path) == p_mumu_1
    assert p_mumu_0 != p_mumu_1

    # Generic ADB pointing at the same MuMu port shares the exact same lock.
    generic_mumu_1 = SimpleNamespace(
        simulator=True,
        simulator_type=10,
        simulator_host="127.0.0.1",
        simulator_port=16416,
    )
    generic_localhost_1 = SimpleNamespace(
        simulator=True,
        simulator_type=10,
        simulator_host="localhost",
        simulator_port=16416,
    )
    generic_remote = SimpleNamespace(
        simulator=True,
        simulator_type=10,
        simulator_host="192.168.1.50",
        simulator_port=5555,
    )
    generic_invalid = SimpleNamespace(
        simulator=True,
        simulator_type=10,
        simulator_host="not://valid",
        simulator_port=0,
    )
    assert game_lock_path_for_config(generic_mumu_1, lock_dir=tmp_path) == p_mumu_1
    assert game_lock_path_for_config(generic_localhost_1, lock_dir=tmp_path) == p_mumu_1
    assert game_lock_path_for_config(generic_remote, lock_dir=tmp_path) != p_mumu_1
    assert game_lock_path_for_config(generic_invalid, lock_dir=tmp_path) == resolve_game_lock_path(
        simulator=True,
        serial=None,
        lock_dir=tmp_path,
    )

    # BlueStacks 5: local multi-instance by instance name vs port vs remote.
    bs_pie = SimpleNamespace(
        simulator=True,
        simulator_type=1,
        simulator_host="127.0.0.1",
        simulator_port=0,
        bluestacks_instance_name="Pie64",
    )
    bs_pie_with_port = SimpleNamespace(
        simulator=True,
        simulator_type=1,
        simulator_host="127.0.0.1",
        simulator_port=5555,
        bluestacks_instance_name="pie64",
    )
    bs_pie_1 = SimpleNamespace(
        simulator=True,
        simulator_type=1,
        simulator_host="127.0.0.1",
        simulator_port=0,
        bluestacks_instance_name="Pie64_1",
    )
    bs_port_only = SimpleNamespace(
        simulator=True,
        simulator_type=1,
        simulator_host="127.0.0.1",
        simulator_port=5565,
        bluestacks_instance_name="",
    )
    bs_auto = SimpleNamespace(
        simulator=True,
        simulator_type=1,
        simulator_host="127.0.0.1",
        simulator_port=0,
        bluestacks_instance_name="",
    )
    bs_remote = SimpleNamespace(
        simulator=True,
        simulator_type=1,
        simulator_host="10.0.0.2",
        simulator_port=5555,
        bluestacks_instance_name="Pie64",
    )
    assert game_lock_path_for_config(bs_pie, lock_dir=tmp_path) == game_lock_path_for_config(
        bs_pie_with_port, lock_dir=tmp_path
    )
    assert game_lock_path_for_config(bs_pie, lock_dir=tmp_path) != game_lock_path_for_config(
        bs_pie_1, lock_dir=tmp_path
    )
    assert game_lock_path_for_config(bs_port_only, lock_dir=tmp_path) == resolve_game_lock_path(
        simulator=True,
        serial="127.0.0.1:5565",
        lock_dir=tmp_path,
    )
    assert game_lock_path_for_config(bs_auto, lock_dir=tmp_path) != game_lock_path_for_config(pc_cfg, lock_dir=tmp_path)
    assert game_lock_path_for_config(bs_remote, lock_dir=tmp_path) == resolve_game_lock_path(
        simulator=True,
        serial="10.0.0.2:5555",
        lock_dir=tmp_path,
    )
