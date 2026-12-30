import os
import shutil
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
WEIGHTS_EXAMPLE = REPO_ROOT / "assets" / "config" / "theme_pack_list.example.yaml"
CONFIG_EXAMPLE = REPO_ROOT / "assets" / "config" / "config.example.yaml"
VERSION_FILE = REPO_ROOT / "assets" / "config" / "version.txt"


def pytest_configure(config: pytest.Config) -> None:
    # 收集测试时 import module.config 就可能创建 ./config.yaml。
    sandbox = tempfile.TemporaryDirectory(prefix="aalc-tests-", ignore_cleanup_errors=True)
    assets = Path(__file__).resolve().parents[1] / "assets"
    for folder in ("config", "game_data"):
        shutil.copytree(assets / folder, Path(sandbox.name) / "assets" / folder)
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
def start_theme_list(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """像程序启动那样，用 tmp_path 里的权重文件新建一个 Theme_pack_list。"""
    # 在 fixture 里 import：conftest 顶层早于 pytest_configure 执行，那时还没切到临时目录
    from module.config import team_import_export, theme_pack_import_export
    from module.config.config import Theme_pack_list
    from utils.singletonmeta import SingletonMeta

    def start() -> Theme_pack_list:
        monkeypatch.delitem(SingletonMeta._instances, Theme_pack_list, raising=False)
        theme_list = Theme_pack_list(
            str(WEIGHTS_EXAMPLE),
            str(tmp_path / "theme_pack_list.yaml"),
            str(tmp_path / "theme_pack_weight"),
            str(tmp_path / "config_backup"),
        )
        monkeypatch.setattr(team_import_export, "theme_list", theme_list)
        monkeypatch.setattr(theme_pack_import_export, "theme_list", theme_list)
        return theme_list

    return start


@pytest.fixture
def start_config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """像程序启动那样，读 tmp_path 里的 config.yaml。"""
    from module.config.config import Config
    from utils.singletonmeta import SingletonMeta

    # 旧版本升级里有按当前目录删文件的步骤
    monkeypatch.chdir(tmp_path)

    def start() -> Config:
        monkeypatch.delitem(SingletonMeta._instances, Config, raising=False)
        return Config(
            str(VERSION_FILE), str(CONFIG_EXAMPLE), str(tmp_path / "config.yaml"), str(tmp_path / "config_backup")
        )

    return start


@pytest.fixture
def team_config(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    """导入导出读写的队伍配置，替换掉全局 cfg，避免改到本机的 config.yaml。"""
    from module.config import team_import_export, theme_pack_import_export

    config = SimpleNamespace(config=SimpleNamespace(teams={}), save=lambda: None)
    monkeypatch.setattr(team_import_export, "cfg", config)
    monkeypatch.setattr(theme_pack_import_export, "cfg", config)
    return config
