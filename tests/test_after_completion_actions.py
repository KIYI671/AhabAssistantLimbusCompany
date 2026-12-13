"""
任务结束后的收尾动作按当前后端的能力退出游戏和模拟器。

导入 module.system_actions 会在当前目录读写 config.yaml，所以在临时目录的子进程里运行。
"""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

SCENARIO = r"""
import json
from types import SimpleNamespace

import module.system_actions as system_actions
from module.controller.emulator import MumuBackend
from module.after_completion_types import (
    ACTION_EXIT_AALC,
    ACTION_EXIT_EMULATOR,
    ACTION_EXIT_GAME,
    POWER_ACTION_NONE,
)


class FakeBackend:
    def __init__(self, is_emulator, supports_emulator_lifecycle):
        self.capabilities = SimpleNamespace(
            display_name="测试后端",
            is_emulator=is_emulator,
            supports_emulator_lifecycle=supports_emulator_lifecycle,
        )
        self.calls = []

    def is_game_running(self):
        return True

    def stop_game(self):
        self.calls.append("stop_game")
        return True

    def close_emulator(self):
        self.calls.append("close_emulator")
        return True


# 模拟器已连接，但前台应用不是游戏
class GameInBackgroundDevice:
    def __init__(self):
        self.calls = []

    def check_game_alive(self):
        return False

    def close_current_app(self):
        self.calls.append("close_current_app")
        return True

    def close_simulator(self):
        self.calls.append("close_simulator")


class ConnectedMumu(MumuBackend):
    def __init__(self, device):
        super().__init__(SimpleNamespace())
        self.device = device
        self.calls = device.calls

    def _device(self):
        return self.device


def run(backend, suspended=False):
    system_actions.get_active_backend = lambda: backend
    system_actions.suspend_completion_actions(suspended)
    exit_aalc = system_actions.execute_after_completion(
        [ACTION_EXIT_GAME, ACTION_EXIT_EMULATOR, ACTION_EXIT_AALC], POWER_ACTION_NONE
    )
    return {"calls": backend.calls, "exit_aalc": exit_aalc}


print(json.dumps({
    "pc": run(FakeBackend(is_emulator=False, supports_emulator_lifecycle=False)),
    "mumu": run(FakeBackend(is_emulator=True, supports_emulator_lifecycle=True)),
    "adb": run(FakeBackend(is_emulator=True, supports_emulator_lifecycle=False)),
    "mumu_game_in_background": run(ConnectedMumu(GameInBackgroundDevice())),
    "queued": run(FakeBackend(is_emulator=True, supports_emulator_lifecycle=True), suspended=True),
}))
"""


def test_after_completion_exits_game_and_emulator_according_to_backend_capabilities(tmp_path: Path) -> None:
    shutil.copytree(REPO_ROOT / "assets" / "config", tmp_path / "assets" / "config")
    env = {**os.environ, "PYTHONPATH": str(REPO_ROOT)}
    result = subprocess.run(
        [sys.executable, "-c", SCENARIO],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr

    outcome = json.loads(result.stdout.strip().splitlines()[-1])
    assert outcome == {
        "pc": {"calls": ["stop_game"], "exit_aalc": True},
        "mumu": {"calls": ["stop_game", "close_emulator"], "exit_aalc": True},
        "adb": {"calls": ["stop_game"], "exit_aalc": True},
        "mumu_game_in_background": {"calls": ["close_current_app", "close_simulator"], "exit_aalc": True},
        "queued": {"calls": [], "exit_aalc": False},
    }
