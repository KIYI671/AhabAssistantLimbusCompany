from __future__ import annotations

import os
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
_session_sandbox: Path | None = None


def pytest_configure(config: pytest.Config) -> None:
    """收集测试前把工作目录切到临时沙箱。

    导入 module.config 会按相对路径创建全局 cfg 并写 ./config.yaml；不切目录的话，
    任何间接导入 module.config 的测试都会改写开发者仓库根目录下的配置。
    """
    global _session_sandbox
    _session_sandbox = Path(tempfile.mkdtemp(prefix="aalc-tests-"))
    shutil.copytree(REPO_ROOT / "assets" / "config", _session_sandbox / "assets" / "config")
    os.chdir(_session_sandbox)


def pytest_unconfigure(config: pytest.Config) -> None:
    # cfg 按相对路径 ./config.yaml 保存，atexit 时的 flush 会写进仓库根目录；
    # pytest 在调用本 hook 前已切回启动目录（_pytest/main.py wrap_session），所以要先切回沙箱再 flush
    config_module = sys.modules.get("module.config")
    if config_module is not None and hasattr(config_module, "cfg") and _session_sandbox is not None:
        os.chdir(_session_sandbox)
        config_module.cfg.flush()
    os.chdir(REPO_ROOT)
    if _session_sandbox is not None:
        shutil.rmtree(_session_sandbox, ignore_errors=True)


@pytest.fixture(scope="session")
def qapp():
    """惰性创建离屏 QApplication，纯无头测试不触发 PySide6 导入。"""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

    return QApplication.instance() or QApplication([])


@pytest.fixture
def fail_on_qt_slot_errors(monkeypatch: pytest.MonkeyPatch):
    """按需拦截 PySide6 槽函数进入 excepthook / unraisablehook 的异常。"""
    caught: list[BaseException] = []
    monkeypatch.setattr(sys, "excepthook", lambda _t, exc, _tb: caught.append(exc))
    monkeypatch.setattr(sys, "unraisablehook", lambda args: caught.append(args.exc_value))
    yield
    assert caught == []
