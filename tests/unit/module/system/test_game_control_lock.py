from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

from module.system.game_control_lock import acquire_game_control_lock, default_game_lock_path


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
