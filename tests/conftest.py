import os
import shutil
import sys
import tempfile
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


@pytest.fixture
def started(monkeypatch):
    from app.workers.script_task import my_script_task

    plans = []
    monkeypatch.setattr(my_script_task, "start", lambda self: plans.append(self.plan))
    return plans


@pytest.fixture
def farming(qapp, started):
    import shiboken6
    from PySide6.QtWidgets import QVBoxLayout, QWidget

    from app.farming_interface import FarmingInterface
    from app.language_manager import LanguageManager

    # 开始前的检查沿父窗口往上找队伍编辑页，主窗口里 FarmingInterface 总有父窗口
    holder = QWidget()
    window = FarmingInterface(holder)
    QVBoxLayout(holder).addWidget(window)
    holder.resize(1080, 700)
    holder.show()
    qapp.processEvents()
    yield window
    # LanguageManager 是全局的，不注销的话后面的测试遍历它会碰到已删除的控件
    manager = LanguageManager()
    for component, _ in manager.translatable_components.copy():
        if holder.isAncestorOf(component):
            manager.unregister_component(component)
    shiboken6.delete(holder)
