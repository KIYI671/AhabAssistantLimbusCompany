from __future__ import annotations

import multiprocessing
import time
from multiprocessing.synchronize import Event
from pathlib import Path
from types import SimpleNamespace

import pytest

from module.system.game_control_lock import (
    GameControlLock,
    acquire_game_control_lock,
    acquire_game_control_lock_for_config,
    default_game_lock_path,
    game_lock_path_for_config,
    resolve_install_dir_lock_path,
)


def hold_composite_lock_until_killed(dir_a: Path, lock_dir: Path, ready: Event) -> None:
    cfg = SimpleNamespace(simulator=True, simulator_type=0, simulator_port=16384)
    lease = acquire_game_control_lock_for_config(cfg, install_dir=dir_a, lock_dir=lock_dir)
    assert lease is not None
    ready.set()
    time.sleep(30)


def test_dual_lock_order_isolation_and_rollback(tmp_path: Path) -> None:
    dir_a, dir_b, lock_dir = tmp_path / "InstallA", tmp_path / "InstallB", tmp_path / "locks"
    (dir_a / "sub").mkdir(parents=True)
    dir_b.mkdir()
    pc_cfg = SimpleNamespace(simulator=False)
    emu1_cfg = SimpleNamespace(simulator=True, simulator_type=0, simulator_port=16384)
    emu2_cfg = SimpleNamespace(simulator=True, simulator_type=0, simulator_port=16416)

    # 同目录即使目标不同也互斥，且拦在目录锁上，不误占模拟器锁。
    lease_a = acquire_game_control_lock_for_config(pc_cfg, install_dir=dir_a, lock_dir=lock_dir)
    assert lease_a is not None
    try:
        assert (
            acquire_game_control_lock_for_config(emu1_cfg, install_dir=dir_a / "sub" / "..", lock_dir=lock_dir) is None
        )
        lease_b = acquire_game_control_lock_for_config(emu1_cfg, install_dir=dir_b, lock_dir=lock_dir)
        assert lease_b is not None
        lease_b.release()

        # 不同目录撞同一目标时拦住后启动方，并立刻回滚其目录锁使其可改连其他目标。
        assert acquire_game_control_lock_for_config(pc_cfg, install_dir=dir_b, lock_dir=lock_dir) is None
        fallback = acquire_game_control_lock_for_config(emu2_cfg, install_dir=dir_b, lock_dir=lock_dir)
        assert fallback is not None
        fallback.release()
    finally:
        lease_a.release()

    # 第二把锁抛出 OSError 时同样回滚第一把锁。
    first_lock = tmp_path / "dir.lock"
    unwritable_target = tmp_path / "directory_not_file"
    unwritable_target.mkdir()
    with pytest.raises(OSError):
        GameControlLock((first_lock, unwritable_target)).try_acquire()
    recovered = acquire_game_control_lock(first_lock)
    assert recovered is not None
    recovered.release()


def test_default_lock_dir_avoids_temp_across_platforms(tmp_path: Path) -> None:
    fake_local = tmp_path / "LocalAppData"
    fake_home = tmp_path / "Home"
    dir_a = tmp_path / "InstallA"
    dir_a.mkdir()

    # Windows：忽略按会话分流的 %TEMP%，优先 LOCALAPPDATA，空值回退 Home。
    win_s1 = {"LOCALAPPDATA": str(fake_local), "TEMP": str(tmp_path / "Temp" / "1")}
    win_s2 = {"LOCALAPPDATA": str(fake_local), "TEMP": str(tmp_path / "Temp" / "2")}
    assert (
        default_game_lock_path(env=win_s1, platform="win32", home=fake_home)
        == default_game_lock_path(env=win_s2, platform="win32", home=fake_home)
        == (fake_local / "AALC" / "aalc_game_control.lock")
    )
    assert default_game_lock_path(env={"LOCALAPPDATA": "   "}, platform="win32", home=fake_home) == (
        fake_home / "AppData" / "Local" / "AALC" / "aalc_game_control.lock"
    )
    assert resolve_install_dir_lock_path(dir_a, env=win_s1).parent == default_game_lock_path(env=win_s1).parent

    # macOS：忽略 $TMPDIR，固定落 ~/Library/Caches/AALC。
    mac_dir = fake_home / "Library" / "Caches" / "AALC"
    assert (
        default_game_lock_path(env={"TMPDIR": "/var/folders/aa/bb/T/"}, platform="darwin", home=fake_home)
        == default_game_lock_path(env={}, platform="darwin", home=fake_home)
        == (mac_dir / "aalc_game_control.lock")
    )

    # Linux：避开 /tmp；绝对 XDG_STATE_HOME 生效，缺失或相对路径回退 ~/.local/state/aalc。
    linux_default = fake_home / ".local" / "state" / "aalc" / "aalc_game_control.lock"
    assert default_game_lock_path(env={"TMPDIR": "/tmp/ns1"}, platform="linux", home=fake_home) == linux_default
    assert (
        default_game_lock_path(env={"XDG_STATE_HOME": "relative/state"}, platform="linux", home=fake_home)
        == linux_default
    )
    assert default_game_lock_path(
        env={"XDG_STATE_HOME": " /custom/xdg/state ", "TMPDIR": "/tmp/private"},
        platform="linux",
        home=fake_home,
    ) == (Path("/custom/xdg/state") / "aalc" / "aalc_game_control.lock")


def test_process_crash_releases_both_dir_and_target_locks(tmp_path: Path) -> None:
    dir_a, dir_b, lock_dir = tmp_path / "InstallA", tmp_path / "InstallB", tmp_path / "locks"
    dir_a.mkdir()
    dir_b.mkdir()
    pc_cfg = SimpleNamespace(simulator=False)
    emu1_cfg = SimpleNamespace(simulator=True, simulator_type=0, simulator_port=16384)

    ctx = multiprocessing.get_context("spawn")
    ready = ctx.Event()
    proc = ctx.Process(target=hold_composite_lock_until_killed, args=(dir_a, lock_dir, ready))
    proc.start()
    try:
        assert ready.wait(timeout=5)
        assert acquire_game_control_lock_for_config(pc_cfg, install_dir=dir_a, lock_dir=lock_dir) is None
        assert acquire_game_control_lock_for_config(emu1_cfg, install_dir=dir_b, lock_dir=lock_dir) is None

        proc.kill()
        proc.join(timeout=5)

        r_a = acquire_game_control_lock_for_config(pc_cfg, install_dir=dir_a, lock_dir=lock_dir)
        r_b = acquire_game_control_lock_for_config(emu1_cfg, install_dir=dir_b, lock_dir=lock_dir)
        assert r_a is not None and r_b is not None
        r_b.release()
        r_a.release()
    finally:
        if proc.is_alive():
            proc.kill()
            proc.join(timeout=5)


def test_emulator_configs_map_to_canonical_valid_lock_files(tmp_path: Path) -> None:
    mumu_default = SimpleNamespace(simulator=True, simulator_type=0, simulator_port=0, mumu_instance_number=-1)
    mumu_port0 = SimpleNamespace(simulator=True, simulator_type=0, simulator_port=16384, mumu_instance_number=-1)
    generic_same = SimpleNamespace(simulator=True, simulator_type=10, simulator_host="localhost", simulator_port=16384)
    mumu_idx1 = SimpleNamespace(simulator=True, simulator_type=0, simulator_port=0, mumu_instance_number=1)

    p_mumu_0 = game_lock_path_for_config(mumu_default, lock_dir=tmp_path)
    assert game_lock_path_for_config(mumu_port0, lock_dir=tmp_path) == p_mumu_0
    assert game_lock_path_for_config(generic_same, lock_dir=tmp_path) == p_mumu_0
    assert game_lock_path_for_config(mumu_idx1, lock_dir=tmp_path) != p_mumu_0

    bs_pie = SimpleNamespace(
        simulator=True, simulator_type=1, simulator_host="127.0.0.1", bluestacks_instance_name="Pie64"
    )
    bs_pie_lower = SimpleNamespace(
        simulator=True, simulator_type=1, simulator_host="127.0.0.1", bluestacks_instance_name="pie64"
    )
    assert game_lock_path_for_config(bs_pie, lock_dir=tmp_path) == game_lock_path_for_config(
        bs_pie_lower, lock_dir=tmp_path
    )

    ipv6_adb = SimpleNamespace(simulator=True, simulator_type=10, simulator_host="::1", simulator_port=5555)
    ipv6_lock = acquire_game_control_lock(game_lock_path_for_config(ipv6_adb, lock_dir=tmp_path))
    assert ipv6_lock is not None
    ipv6_lock.release()
