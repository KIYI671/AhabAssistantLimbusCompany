"""
MuMu 连接类的关闭游戏与断开连接。

真实的 `MumuControl` 只替换三处外部依赖：拉起模拟器的启动步骤、nemu IPC 动态库和 adb server。
导入 mumu_control 会在当前目录读写 config.yaml，所以在临时目录的子进程里运行。
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
GAME_PACKAGE = "com.ProjectMoon.LimbusCompany"

FAKE_MUMU = r"""
import json
import sys
from types import SimpleNamespace

import module.automation.input_handlers.simulator.mumu_control as mumu_module
from module.automation.input_handlers.simulator.mumu_control import MumuControl, NemuIpcError
from module.controller.emulator import MumuBackend

events = []


class FakeAdbDevice:
    def app_current(self):
        return SimpleNamespace(package="com.android.launcher")

    def app_stop(self, package):
        events.append(f"app_stop {package}")


class FakeAdb:
    def device(self, serial):
        events.append(f"adb.device {serial}")
        return FakeAdbDevice()

    def disconnect(self, serial):
        events.append(f"adb.disconnect {serial}")
        return f"disconnected {serial}"


class FakeNemuLib:
    def __init__(self, connect_id, disconnect_error=None):
        self.connect_id = connect_id
        self.disconnect_error = disconnect_error

        def nemu_connect(folder, instance):
            return self.connect_id

        def nemu_disconnect(connect_id):
            events.append(f"nemu_disconnect {connect_id}")
            if self.disconnect_error is not None:
                raise self.disconnect_error
            return 0

        self.nemu_connect = nemu_connect
        self.nemu_disconnect = nemu_disconnect


next_libs = []


def fake_start(self):
    self.lib = next_libs.pop(0)
    self.install_path = "C:/MuMu/shell/MuMuPlayer.exe"
    self.connect()


mumu_module.adb = FakeAdb()
MumuControl.mumu_control_api_backend = lambda self: None
MumuControl.start = fake_start
MumuControl.adb_connect = lambda self, _depth=0: None
MumuControl.get_mumu_adb_port = lambda self, *args, **kwargs: "127.0.0.1:16384"
backend = MumuBackend(SimpleNamespace(simulator_port=0, mumu_instance_number=0))
"""


def run_scenario(tmp_path: Path, scenario: str) -> dict[str, object]:
    shutil.copytree(REPO_ROOT / "assets" / "config", tmp_path / "assets" / "config")
    result = subprocess.run(
        [sys.executable, "-c", FAKE_MUMU + scenario],
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": str(REPO_ROOT)},
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-3000:]
    return json.loads(result.stdout.strip().splitlines()[-1])


def test_stop_game_stops_the_game_package_even_when_another_app_is_in_front(tmp_path: Path) -> None:
    outcome = run_scenario(
        tmp_path,
        """
next_libs.append(FakeNemuLib(connect_id=5))
backend.connect()
stopped = backend.stop_game()
print(json.dumps({"stopped": stopped, "events": events}))
""",
    )

    assert outcome == {
        "stopped": True,
        "events": ["adb.device 127.0.0.1:16384", f"app_stop {GAME_PACKAGE}"],
    }


def test_reconnect_succeeds_after_the_old_nemu_connection_fails_to_disconnect(tmp_path: Path) -> None:
    outcome = run_scenario(
        tmp_path,
        """
next_libs.append(FakeNemuLib(connect_id=5, disconnect_error=NemuIpcError("Emulator instance is probably dead")))
next_libs.append(FakeNemuLib(connect_id=9))
backend.connect()
old = MumuControl.connection_device
backend.connect()
new = MumuControl.connection_device
print(json.dumps({
    "old_connect_id": old.connect_id,
    "new_is_a_new_device": new is not old,
    "new_connect_id": new.connect_id,
    "events": events,
}))
""",
    )

    assert outcome == {
        "old_connect_id": 0,
        "new_is_a_new_device": True,
        "new_connect_id": 9,
        "events": ["nemu_disconnect 5", "adb.disconnect 127.0.0.1:16384"],
    }
