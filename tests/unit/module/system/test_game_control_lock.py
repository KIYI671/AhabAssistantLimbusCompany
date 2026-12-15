from __future__ import annotations

import multiprocessing
import os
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


def test_same_install_dir_blocks_main_and_twin_even_on_pc_and_emulator(tmp_path: Path) -> None:
    # 同一安装目录的主桌面与桌面分身共用 config/ 与日志，即使分别选 PC 和模拟器也不能同时跑任务。
    dir_a, dir_b, lock_dir = tmp_path / "InstallA", tmp_path / "InstallB", tmp_path / "locks"
    (dir_a / "sub").mkdir(parents=True)
    dir_b.mkdir()
    pc_cfg = SimpleNamespace(simulator=False)
    emu_cfg = SimpleNamespace(simulator=True, simulator_type=0, simulator_port=16384)

    lease_pc = acquire_game_control_lock_for_config(pc_cfg, install_dir=dir_a, lock_dir=lock_dir)
    assert lease_pc is not None
    try:
        assert (
            acquire_game_control_lock_for_config(emu_cfg, install_dir=dir_a / "sub" / "..", lock_dir=lock_dir) is None
        )

        # 同目录冲突只拦在目录锁上，不能误占模拟器目标锁而挡住其他安装目录。
        lease_other_dir = acquire_game_control_lock_for_config(emu_cfg, install_dir=dir_b, lock_dir=lock_dir)
        assert lease_other_dir is not None
        lease_other_dir.release()
    finally:
        lease_pc.release()


def test_different_install_dirs_can_run_pc_and_emulators_concurrently(tmp_path: Path) -> None:
    # 不同安装目录配置独立：目录 A 跑 PC + 目录 B 跑模拟器，或分别连两台不同模拟器，均可同时运行。
    dir_a, dir_b, lock_dir = tmp_path / "InstallA", tmp_path / "InstallB", tmp_path / "locks"
    dir_a.mkdir()
    dir_b.mkdir()
    pc_cfg = SimpleNamespace(simulator=False)
    emu1_cfg = SimpleNamespace(simulator=True, simulator_type=0, simulator_port=16384)
    emu2_cfg = SimpleNamespace(simulator=True, simulator_type=0, simulator_port=16416)

    lease_pc = acquire_game_control_lock_for_config(pc_cfg, install_dir=dir_a, lock_dir=lock_dir)
    lease_emu1 = acquire_game_control_lock_for_config(emu1_cfg, install_dir=dir_b, lock_dir=lock_dir)
    assert lease_pc is not None and lease_emu1 is not None
    lease_emu1.release()
    lease_pc.release()

    lease_a_emu1 = acquire_game_control_lock_for_config(emu1_cfg, install_dir=dir_a, lock_dir=lock_dir)
    lease_b_emu2 = acquire_game_control_lock_for_config(emu2_cfg, install_dir=dir_b, lock_dir=lock_dir)
    assert lease_a_emu1 is not None and lease_b_emu2 is not None
    lease_b_emu2.release()
    lease_a_emu1.release()


def test_different_install_dirs_targeting_same_game_block_without_wedging_loser_dir(tmp_path: Path) -> None:
    # 不同目录撞上同一台 PC 或同一台模拟器时必须拦住后启动的一方，且失败方必须立即退回自己的目录锁以便改连其他目标。
    dir_a, dir_b, lock_dir = tmp_path / "InstallA", tmp_path / "InstallB", tmp_path / "locks"
    dir_a.mkdir()
    dir_b.mkdir()
    pc_cfg = SimpleNamespace(simulator=False)
    emu1_cfg = SimpleNamespace(simulator=True, simulator_type=0, simulator_port=16384)
    emu2_cfg = SimpleNamespace(simulator=True, simulator_type=0, simulator_port=16416)

    for shared_cfg in (pc_cfg, emu1_cfg):
        lease_a = acquire_game_control_lock_for_config(shared_cfg, install_dir=dir_a, lock_dir=lock_dir)
        assert lease_a is not None
        try:
            assert acquire_game_control_lock_for_config(shared_cfg, install_dir=dir_b, lock_dir=lock_dir) is None
            fallback = acquire_game_control_lock_for_config(emu2_cfg, install_dir=dir_b, lock_dir=lock_dir)
            assert fallback is not None
            fallback.release()
        finally:
            lease_a.release()

    # 第二把锁路径不可打开（OSError）时同样必须回滚第一把锁。
    first_lock = tmp_path / "dir.lock"
    unwritable_target = tmp_path / "directory_not_file"
    unwritable_target.mkdir()
    with pytest.raises(OSError):
        GameControlLock((first_lock, unwritable_target)).try_acquire()
    recovered = acquire_game_control_lock(first_lock)
    assert recovered is not None
    recovered.release()


def test_windows_lock_dir_uses_localappdata_across_per_session_temp(tmp_path: Path) -> None:
    # Windows 远程桌面/子会话开启 PerSessionTempDir 会把 %TEMP% 拆成会话私有目录，锁必须落在同一用户的 %LOCALAPPDATA%\AALC。
    if os.name != "nt":
        return

    fake_local = tmp_path / "LocalAppData"
    dir_a = tmp_path / "InstallA"
    dir_a.mkdir()
    env_s1 = {"LOCALAPPDATA": str(fake_local), "TEMP": str(tmp_path / "Temp" / "1")}
    env_s2 = {"LOCALAPPDATA": str(fake_local), "TEMP": str(tmp_path / "Temp" / "2")}

    assert (
        default_game_lock_path(env=env_s1)
        == default_game_lock_path(env=env_s2)
        == (fake_local / "AALC" / "aalc_game_control.lock")
    )
    dir_lock_s1 = resolve_install_dir_lock_path(str(dir_a).lower(), env=env_s1)
    dir_lock_s2 = resolve_install_dir_lock_path(str(dir_a).upper(), env=env_s2)
    assert dir_lock_s1 == dir_lock_s2
    assert dir_lock_s1.parent == fake_local / "AALC"


def test_process_crash_releases_both_dir_and_target_locks(tmp_path: Path) -> None:
    # 任务进程崩溃或被任务管理器强杀后，操作系统必须自动释放目录锁与目标锁，不能留下死锁文件。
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


def test_stale_release_from_previous_run_does_not_unlock_new_run(tmp_path: Path) -> None:
    # 快速“停止→再开始”时，上一轮 QThread 迟到的 finished 回调调用旧租约 release() 不能把新一轮任务的锁解开。
    lock_file = tmp_path / "game.lock"
    run1_lock = acquire_game_control_lock(lock_file)
    assert run1_lock is not None
    run1_lock.release()

    run2_lock = acquire_game_control_lock(lock_file)
    assert run2_lock is not None
    try:
        run1_lock.release()
        assert acquire_game_control_lock(lock_file) is None
    finally:
        run2_lock.release()


def test_emulator_configs_pointing_to_same_instance_share_target_lock(tmp_path: Path) -> None:
    # MuMu 默认端口 0、显式 16384 与通用 ADB localhost:16384 指向同一实例，必须共用目标锁；多开实例与 IPv6 地址各自独立落盘。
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
    bs_pie_1 = SimpleNamespace(
        simulator=True, simulator_type=1, simulator_host="127.0.0.1", bluestacks_instance_name="Pie64_1"
    )
    assert game_lock_path_for_config(bs_pie, lock_dir=tmp_path) == game_lock_path_for_config(
        bs_pie_lower, lock_dir=tmp_path
    )
    assert game_lock_path_for_config(bs_pie, lock_dir=tmp_path) != game_lock_path_for_config(
        bs_pie_1, lock_dir=tmp_path
    )

    ipv6_adb = SimpleNamespace(simulator=True, simulator_type=10, simulator_host="::1", simulator_port=5555)
    ipv6_lock = acquire_game_control_lock(game_lock_path_for_config(ipv6_adb, lock_dir=tmp_path))
    assert ipv6_lock is not None
    ipv6_lock.release()
