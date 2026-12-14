import json
import os
import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]


def pytest_configure(config: pytest.Config) -> None:
    # 收集测试时 import module.config 就可能创建 ./config.yaml。
    sandbox = tempfile.TemporaryDirectory(prefix="aalc-tests-", ignore_cleanup_errors=True)
    assets = Path(__file__).resolve().parents[1] / "assets" / "config"
    shutil.copytree(assets, Path(sandbox.name) / "assets" / "config")
    os.chdir(sandbox.name)

    def cleanup() -> None:
        try:
            # pytest 已切回启动目录，须回到临时目录写完配置，避免 atexit 写入仓库。
            os.chdir(sandbox.name)
            cfg = getattr(sys.modules.get("module.config"), "cfg", None)
            if cfg is not None:
                cfg.flush()
        finally:
            os.chdir(config.invocation_params.dir)
            sandbox.cleanup()

    config.add_cleanup(cleanup)


@pytest.fixture(scope="session")
def qapp():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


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
            # 子进程默认按系统区域编码输出（英文 Windows 上是 cp1252，写不了中文），这里和下面的解码统一成 UTF-8
            env={
                **os.environ,
                "PYTHONPATH": str(REPO_ROOT),
                "QT_QPA_PLATFORM": "offscreen",
                "PYTHONIOENCODING": "utf-8",
            },
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=120,
            check=False,
        )
        assert result.returncode == 0, result.stderr[-3000:]
        return json.loads(result.stdout.strip().splitlines()[-1])

    return run
