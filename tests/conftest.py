import json
import os
import shutil
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def run_scenario(tmp_path: Path) -> Callable[[str], Any]:
    """在临时目录的子进程里运行一段代码，返回它最后一行打印的 JSON。

    导入 module.config 会在当前目录读写 config.yaml，所以不能在仓库目录里直接 import。
    """
    shutil.copytree(REPO_ROOT / "assets" / "config", tmp_path / "assets" / "config")

    def run(code: str) -> Any:
        result = subprocess.run(
            [sys.executable, "-c", code],
            cwd=tmp_path,
            env={**os.environ, "PYTHONPATH": str(REPO_ROOT), "QT_QPA_PLATFORM": "offscreen"},
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
            check=False,
        )
        assert result.returncode == 0, result.stderr[-3000:]
        return json.loads(result.stdout.strip().splitlines()[-1])

    return run
