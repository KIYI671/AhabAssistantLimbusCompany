"""mumu_recovery.py 单元测试：强制抬手、输入通道重连、ADB 兜底点击、重启游戏与重启模拟器实例。"""

from __future__ import annotations

import json
import subprocess
from types import SimpleNamespace

from module.automation.input_handlers.simulator.mumu_recovery import MumuRecovery


class _FakeAdbDevice:
    def __init__(self, *, fail_first_shell: bool = False) -> None:
        self.shell_calls: list[str] = []
        self.stopped_packages: list[str] = []
        self.started_packages: list[str] = []
        self._fail_first_shell = fail_first_shell

    def shell(self, cmd: str, timeout: float | None = None) -> str:
        self.shell_calls.append(cmd)
        if self._fail_first_shell:
            self._fail_first_shell = False
            raise RuntimeError("device offline")
        return ""

    def app_stop(self, pkg: str) -> None:
        self.stopped_packages.append(pkg)

    def app_start(self, pkg: str) -> None:
        self.started_packages.append(pkg)


class _FakeAdbClient:
    def __init__(self, device: _FakeAdbDevice) -> None:
        self._device = device
        self.disconnected: list[str] = []
        self.connected: list[str] = []

    def disconnect(self, addr: str) -> str:
        self.disconnected.append(addr)
        return f"disconnected {addr}"

    def connect(self, addr: str, timeout: float | None = None) -> str:
        self.connected.append(addr)
        return f"connected to {addr}"

    def device(self, addr: str) -> _FakeAdbDevice:
        return self._device


class _FakeMumuController:
    def __init__(self, *, touch_up_ret: int = 0, fail_nonzero_display: bool = False) -> None:
        self.connect_id = 101
        self.display_id = 2 if fail_nonzero_display else 0
        self.multi_instance_number = 1
        self.port = "127.0.0.1:16416"
        self.exe_path = r"C:\Program Files\Netease\MuMuPlayer-12.0\shell\MuMuManager.exe"
        self.game_package_name = "com.ProjectMoon.LimbusCompany"
        self.device: _FakeAdbDevice | None = None
        self.touch_up_calls: list[tuple[int, int]] = []
        self.disconnect_calls = 0
        self.connect_calls = 0
        self.resolution_calls: list[int] = []
        self._fail_nonzero_display = fail_nonzero_display

        def _touch_up(connect_id: int, display_id: int) -> int:
            self.touch_up_calls.append((connect_id, display_id))
            return touch_up_ret

        self.lib = SimpleNamespace(nemu_input_event_touch_up=_touch_up)

    def ev_run_sync(self, func, *args, timeout: float = 1.0):
        return func(*args)

    def disconnect(self) -> None:
        self.disconnect_calls += 1
        self.connect_id = 0

    def connect(self) -> None:
        self.connect_calls += 1
        self.connect_id = 202

    def get_resolution(self) -> None:
        self.resolution_calls.append(self.display_id)
        if self._fail_nonzero_display and self.display_id != 0:
            raise RuntimeError("invalid display_id")


def test_release_stuck_touch_success_and_error_code() -> None:
    ctrl_ok = _FakeMumuController(touch_up_ret=0)
    recovery_ok = MumuRecovery(ctrl_ok)
    assert recovery_ok.release_stuck_touch() is True
    assert ctrl_ok.touch_up_calls == [(101, 0)]

    ctrl_err = _FakeMumuController(touch_up_ret=1722)
    recovery_err = MumuRecovery(ctrl_err)
    assert recovery_err.release_stuck_touch() is False
    assert ctrl_err.touch_up_calls == [(101, 0)]


def test_reconnect_input_resets_display_id_and_reconnects_adb() -> None:
    ctrl = _FakeMumuController(fail_nonzero_display=True)
    adb_device = _FakeAdbDevice()
    adb_client = _FakeAdbClient(adb_device)

    recovery = MumuRecovery(ctrl, adb_client=adb_client)
    assert recovery.reconnect_input(reconnect_adb=True, refresh_display=True) is True
    assert ctrl.disconnect_calls == 1
    assert ctrl.connect_calls == 1
    assert ctrl.connect_id == 202
    assert ctrl.display_id == 0
    assert ctrl.resolution_calls == [2, 0]
    assert adb_client.disconnected == ["127.0.0.1:16416"]
    assert adb_client.connected == ["127.0.0.1:16416"]


def test_fallback_adb_tap_recovers_after_transient_offline() -> None:
    ctrl = _FakeMumuController()
    adb_device = _FakeAdbDevice(fail_first_shell=True)
    adb_client = _FakeAdbClient(adb_device)
    ctrl.device = adb_device

    recovery = MumuRecovery(ctrl, adb_client=adb_client)
    assert recovery.fallback_adb_tap(640.8, 360.2) is True
    assert adb_device.shell_calls == ["input tap 640 360", "input tap 640 360"]
    assert adb_client.disconnected == ["127.0.0.1:16416"]
    assert adb_client.connected == ["127.0.0.1:16416"]


def test_restart_game_via_adb_stops_and_starts_package() -> None:
    ctrl = _FakeMumuController()
    adb_device = _FakeAdbDevice()
    adb_client = _FakeAdbClient(adb_device)
    ctrl.device = adb_device
    slept: list[float] = []

    recovery = MumuRecovery(ctrl, adb_client=adb_client, sleep_fn=slept.append)
    assert recovery.restart_game_via_adb(wait_seconds=1.5) is True
    assert adb_device.stopped_packages == ["com.ProjectMoon.LimbusCompany"]
    assert adb_device.started_packages == ["com.ProjectMoon.LimbusCompany"]
    assert slept == [1.5]


def test_restart_mumu_instance_runs_manager_lifecycle_and_reconnects() -> None:
    ctrl = _FakeMumuController()
    adb_device = _FakeAdbDevice()
    adb_client = _FakeAdbClient(adb_device)
    recorded_cmds: list[list[str]] = []

    def _fake_runner(cmd: list[str], *, timeout: float = 10.0) -> subprocess.CompletedProcess[str]:
        recorded_cmds.append(list(cmd))
        if "info" in cmd:
            return subprocess.CompletedProcess(
                cmd,
                0,
                stdout=json.dumps({"player_state": "start_finished"}),
                stderr="",
            )
        return subprocess.CompletedProcess(cmd, 0, stdout="", stderr="")

    recovery = MumuRecovery(
        ctrl,
        adb_client=adb_client,
        subprocess_runner=_fake_runner,
        sleep_fn=lambda _s: None,
    )
    assert recovery.restart_mumu_instance(shutdown_wait=0.0, launch_timeout=10.0, poll_interval=0.1) is True
    assert [c[1:] for c in recorded_cmds] == [
        ["control", "-v", "1", "shutdown"],
        ["control", "-v", "1", "launch"],
        ["info", "-v", "1"],
    ]
    assert ctrl.connect_id == 202
    assert adb_client.connected == ["127.0.0.1:16416"]
