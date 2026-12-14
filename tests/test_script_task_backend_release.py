"""
任务中途异常退出时，本次运行使用的后端仍要恢复游戏窗口并释放连接。

导入任务模块会在当前目录读写 config.yaml，所以在临时目录的子进程里运行。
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

import tasks.base.script_task_scheme as scheme
from module.my_error.my_error import userStopError


class RecordingBackend:
    capabilities = SimpleNamespace(display_name="测试后端")

    def __init__(self):
        self.calls = []

    def reset_window(self, activate=False):
        self.calls.append(f"reset_window activate={activate}")

    def cleanup(self):
        self.calls.append("cleanup")


backend = RecordingBackend()
scheme.get_active_backend = lambda: backend


def stopped_by_user():
    raise userStopError("用户停止")


scheme.auto.init_game = stopped_by_user
try:
    scheme.script_task()
    outcome = "returned"
except userStopError:
    outcome = "raised"
print(json.dumps({"outcome": outcome, "calls": backend.calls}))
"""


def test_script_task_resets_window_and_releases_backend_when_it_exits_with_an_error(tmp_path: Path) -> None:
    shutil.copytree(REPO_ROOT / "assets" / "config", tmp_path / "assets" / "config")
    result = subprocess.run(
        [sys.executable, "-c", SCENARIO],
        cwd=tmp_path,
        env={**os.environ, "PYTHONPATH": str(REPO_ROOT), "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    assert result.returncode == 0, result.stderr[-3000:]

    outcome = json.loads(result.stdout.strip().splitlines()[-1])
    assert outcome == {"outcome": "raised", "calls": ["reset_window activate=False", "cleanup"]}
