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
