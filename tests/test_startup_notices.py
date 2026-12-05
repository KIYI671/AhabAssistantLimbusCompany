from __future__ import annotations

from pathlib import Path

import pytest
from PySide6.QtWidgets import QApplication, QWidget
from qfluentwidgets import InfoBar

from app import format_notices


@pytest.fixture
def show_notices(monkeypatch: pytest.MonkeyPatch):
    """像主窗口启动后那样弹提示，返回弹出来的 (标题, 正文)。"""
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    app = QApplication.instance() or QApplication([])
    windows: list[QWidget] = []

    def show(config, theme_list) -> list[tuple[str, str]]:
        monkeypatch.setattr(format_notices, "cfg", config)
        monkeypatch.setattr(format_notices, "theme_list", theme_list)
        window = QWidget()
        window.resize(1000, 700)
        windows.append(window)
        format_notices.show_startup_notices(window)
        app.processEvents()
        # 提示要一直留到用户自己关掉
        assert all(bar.duration < 0 and bar.isClosable for bar in window.findChildren(InfoBar))
        # 正文会按窗口宽度折行
        return [(bar.title, bar.content.replace("\n", "")) for bar in window.findChildren(InfoBar)]

    yield show
    for window in windows:
        window.deleteLater()


def test_upgrade_is_announced_once(tmp_path: Path, start_config, start_theme_list, show_notices) -> None:
    (tmp_path / "config.yaml").write_text(
        "config_version: 1794153600\nteams:\n  '1':\n    team_system: 4\n", encoding="utf-8"
    )
    (tmp_path / "theme_pack_list.yaml").write_text("theme_pack_list_cn:\n  我自己加的: 3\n", encoding="utf-8")
    config, theme_list = start_config(), start_theme_list()

    [(title, content)] = show_notices(config, theme_list)

    [backup] = (tmp_path / "config_backup").glob("pre-migration-*")
    assert title == "旧设置已升级为新格式"
    assert "队伍体系、主题包权重" in content
    assert backup.name in content
    assert "我自己加的" in content
    assert show_notices(config, theme_list) == []


def test_unreadable_newer_files_are_listed(tmp_path: Path, start_config, start_theme_list, show_notices) -> None:
    (tmp_path / "theme_pack_list.yaml").write_text("format_version: 3\n", encoding="utf-8")

    [(title, content)] = show_notices(start_config(), start_theme_list())

    assert title == "无法读取新版文件"
    assert "theme_pack_list.yaml" in content
