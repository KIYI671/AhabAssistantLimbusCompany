"""配置与运行时状态落盘的回归测试：原子写盘、跨进程合并与旧配置迁移。"""

from __future__ import annotations

from pathlib import Path

import pytest

from module.config.file_io import atomic_write_text


def test_failed_write_keeps_previous_file_intact(tmp_path: Path) -> None:
    target = tmp_path / "config.yaml"
    target.write_text("game_path: old\n", encoding="utf-8")

    # 孤立代理字符无法编码为 UTF-8，模拟写到一半出错（磁盘满、进程被结束等）
    with pytest.raises(UnicodeEncodeError):
        atomic_write_text(target, "game_path: \ud800\n")

    assert target.read_text(encoding="utf-8") == "game_path: old\n"
    assert [p.name for p in tmp_path.iterdir()] == ["config.yaml"]


def test_restart_reads_back_saved_settings(make_config) -> None:
    cfg = make_config()
    cfg.set_value("game_path", "D:/Games/LimbusCompany.exe")
    cfg.flush()

    # 第二次启动时 config.yaml 已存在：加载后写回不能因文件仍被打开而失败（Windows）
    restarted = make_config()

    assert restarted.get_value("game_path") == "D:/Games/LimbusCompany.exe"


def test_stale_process_save_keeps_settings_changed_by_another_process(make_config) -> None:
    # 两个实例各有一份内存配置，等同主桌面与桌面分身两个进程共用一个 config.yaml
    main_desktop = make_config()
    twin = make_config()

    main_desktop.set_value("game_path", "D:/Games/LimbusCompany.exe")
    main_desktop.flush()
    twin.set_value("zoom_scale", 150)
    twin.flush()

    on_disk = make_config()
    assert on_disk.get_value("game_path") == "D:/Games/LimbusCompany.exe"
    assert on_disk.get_value("zoom_scale") == 150
    # 分身写盘时顺带采纳了主桌面的新值，之后再写也不会把它改回去
    assert twin.get_value("game_path") == "D:/Games/LimbusCompany.exe"


def test_startup_save_keeps_setting_another_process_saved_while_loading(make_config, monkeypatch) -> None:
    from module.config.config import Config

    main_desktop = make_config()
    backup_then_main_desktop_saves = Config.backup_config

    # 分身启动时在读盘之后、首次写盘之前，主桌面保存了一项设置
    def main_desktop_saves_meanwhile(self) -> None:
        monkeypatch.setattr(Config, "backup_config", backup_then_main_desktop_saves)
        backup_then_main_desktop_saves(self)
        main_desktop.set_value("game_path", "D:/Games/LimbusCompany.exe")
        main_desktop.flush()

    monkeypatch.setattr(Config, "backup_config", main_desktop_saves_meanwhile)
    twin = make_config()

    assert twin.get_value("game_path") == "D:/Games/LimbusCompany.exe"
    assert make_config().get_value("game_path") == "D:/Games/LimbusCompany.exe"


def test_reload_from_disk_keeps_unsaved_local_changes(make_config) -> None:
    main_desktop = make_config()
    twin = make_config()
    twin.unsaved_set_value("zoom_scale", 125)

    main_desktop.set_value("game_path", "E:/Limbus/LimbusCompany.exe")
    main_desktop.flush()
    twin.reload_from_disk()

    assert twin.get_value("game_path") == "E:/Limbus/LimbusCompany.exe"
    assert twin.get_value("zoom_scale") == 125
