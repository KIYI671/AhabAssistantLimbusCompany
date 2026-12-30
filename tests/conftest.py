"""测试全局夹具：全局隔离工作目录、仓库根目录、配置实例工厂。"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

import pytest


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


REPO_ROOT: Path = Path(__file__).resolve().parents[1]


@pytest.fixture
def config_sandbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """独立的配置工作目录：复制 assets/config/ 并切换到 tmp_path。"""
    shutil.copytree(REPO_ROOT / "assets" / "config", tmp_path / "assets" / "config")
    monkeypatch.chdir(tmp_path)
    return tmp_path


@pytest.fixture
def make_config(config_sandbox: Path, monkeypatch: pytest.MonkeyPatch) -> Callable[[], object]:
    """在 config_sandbox 里构造新的 Config 实例（绕过进程内单例），模拟一次程序启动。"""
    from module.config.config import Config
    from utils.singletonmeta import SingletonMeta

    monkeypatch.setitem(SingletonMeta._instances, Config, None)

    def start() -> Config:
        SingletonMeta._instances.pop(Config, None)
        return Config(
            "assets/config/version.txt",
            "assets/config/config.example.yaml",
            "config.yaml",
            "config_backup",
        )

    return start
