from __future__ import annotations

import atexit
import shutil
import tempfile
from pathlib import Path
from types import SimpleNamespace

import pytest

import module

# module.config 一被 import 就按这些路径读写并可能升级文件（cfg、theme_list 是模块级实例），
# 所以要在任何 import module.config 之前换到临时目录
_IMPORT_DIR = Path(tempfile.mkdtemp(prefix="aalc-tests-"))
atexit.register(shutil.rmtree, _IMPORT_DIR, ignore_errors=True)
module.CONFIG_PATH = str(_IMPORT_DIR / "config.yaml")
module.THEME_PACK_LIST_PATH = str(_IMPORT_DIR / "theme_pack_list.yaml")
module.THEME_PACK_WEIGHT_PATH = str(_IMPORT_DIR / "theme_pack_weight")
module.BACKUP_PATH = str(_IMPORT_DIR / "config_backup")

from module.config import team_import_export, theme_pack_import_export  # noqa: E402
from module.config.config import Config, Theme_pack_list  # noqa: E402
from utils.singletonmeta import SingletonMeta  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]
WEIGHTS_EXAMPLE = REPO_ROOT / "assets" / "config" / "theme_pack_list.example.yaml"
CONFIG_EXAMPLE = REPO_ROOT / "assets" / "config" / "config.example.yaml"
VERSION_FILE = REPO_ROOT / "assets" / "config" / "version.txt"


@pytest.fixture
def start_theme_list(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """像程序启动那样，用 tmp_path 里的权重文件新建一个 Theme_pack_list。"""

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
    config = SimpleNamespace(config=SimpleNamespace(teams={}), save=lambda: None)
    monkeypatch.setattr(team_import_export, "cfg", config)
    monkeypatch.setattr(theme_pack_import_export, "cfg", config)
    return config
