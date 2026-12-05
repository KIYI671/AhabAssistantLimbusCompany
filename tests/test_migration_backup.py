from __future__ import annotations

import os
import shutil
from pathlib import Path

from ruamel.yaml import YAML

from module.config.legacy.migration_record import MigrationNotice, take_pending_notice

LEGACY_WEIGHTS = Path(__file__).parent / "fixtures" / "legacy_theme_pack_list.yaml"
LEGACY_CONFIG = """\
# 用户自己写的备注
config_version: 1794153600
teams:
  '1':
    team_system: 4
    choose_opening_bonus: true
    opening_bonus: [1, 1, 0, 0, 0, 0, 0, 0, 0, 0]
    opening_bonus_level: [2, 0, 0, 0, 0, 0, 0, 0, 0, 0]
"""


def _pre_migration_dirs(root: Path) -> list[Path]:
    return sorted((root / "config_backup").glob("pre-migration-*"))


def _write_legacy_files(root: Path) -> dict[str, bytes]:
    (root / "config.yaml").write_text(LEGACY_CONFIG, encoding="utf-8")
    shutil.copy(LEGACY_WEIGHTS, root / "theme_pack_list.yaml")
    (root / "theme_pack_weight").mkdir()
    team = root / "theme_pack_weight" / "theme_pack_weight_team_1.yaml"
    team.write_text(
        "theme_pack_list_cn:\n  遗忘: 7\n  我自己加的: 3\ntheme_pack_list:\n  my_pack: 1\n", encoding="utf-8"
    )
    names = ("config.yaml", "theme_pack_list.yaml", "theme_pack_weight/theme_pack_weight_team_1.yaml")
    return {name: (root / name).read_bytes() for name in names}


def test_first_start_after_upgrade_keeps_the_original_files(tmp_path: Path, start_config, start_theme_list) -> None:
    originals = _write_legacy_files(tmp_path)

    config = start_config()
    start_theme_list()

    team = config.config.teams["1"]
    assert (team.team_system, team.opening_bonus[:2]) == ("poise", [3, 1])
    [backup] = _pre_migration_dirs(tmp_path)
    assert {name: (backup / name).read_bytes() for name in originals} == originals
    assert take_pending_notice(tmp_path / "config_backup") == MigrationNotice(
        backup_dir=str(backup),
        upgraded=["opening_bonus", "team_system", "theme_pack_weights"],
        dropped_keywords=["my_pack", "我自己加的"],
    )


def test_later_starts_neither_back_up_nor_notify_again(tmp_path: Path, start_config, start_theme_list) -> None:
    _write_legacy_files(tmp_path)
    start_config()
    start_theme_list()
    take_pending_notice(tmp_path / "config_backup")

    start_config()
    start_theme_list()

    assert len(_pre_migration_dirs(tmp_path)) == 1
    assert take_pending_notice(tmp_path / "config_backup") is None


def test_notice_survives_a_restart_before_the_window_shows(tmp_path: Path, start_config, start_theme_list) -> None:
    # main.py 在提权重启前就加载了配置：做迁移的进程不显示界面
    _write_legacy_files(tmp_path)
    start_config()
    start_theme_list()

    start_config()
    start_theme_list()

    notice = take_pending_notice(tmp_path / "config_backup")
    assert notice is not None
    assert "team_system" in notice.upgraded


def test_current_format_files_are_not_backed_up(tmp_path: Path, start_config, start_theme_list) -> None:
    (tmp_path / "theme_pack_list.yaml").write_text("theme_pack_weights:\n  1001: 4\n", encoding="utf-8")
    start_config()
    start_theme_list()
    start_config()

    assert _pre_migration_dirs(tmp_path) == []
    assert take_pending_notice(tmp_path / "config_backup") is None


def test_weights_marked_version_1_are_backed_up_before_upgrading(tmp_path: Path, start_theme_list) -> None:
    path = tmp_path / "theme_pack_list.yaml"
    path.write_text("format_version: 1\ntheme_pack_list_cn:\n  遗忘: 7\n", encoding="utf-8")
    original = path.read_bytes()

    theme_list = start_theme_list()

    [backup] = _pre_migration_dirs(tmp_path)
    assert (backup / "theme_pack_list.yaml").read_bytes() == original
    assert theme_list.config["theme_pack_weights"][1001] == 7


def test_restoring_from_a_legacy_backup_keeps_that_backup(tmp_path: Path, start_config) -> None:
    # config.yaml 为空时从最新的备份恢复，要留下的是实际读到的那份内容
    (tmp_path / "config.yaml").write_text("", encoding="utf-8")
    (tmp_path / "config_backup").mkdir()
    # 恢复时按创建时间取最新的；时间相同则按文件名，所以旧的叫 b
    (tmp_path / "config_backup" / "config_b.yaml").write_text("teams: {}\n", encoding="utf-8")
    latest = tmp_path / "config_backup" / "config_a.yaml"
    latest.write_text(LEGACY_CONFIG, encoding="utf-8")

    start_config()

    [backup] = _pre_migration_dirs(tmp_path)
    assert (backup / "config.yaml").read_text(encoding="utf-8") == LEGACY_CONFIG


def test_rotating_daily_backups_keeps_the_pre_migration_copy(tmp_path: Path, start_config) -> None:
    (tmp_path / "config.yaml").write_text(LEGACY_CONFIG, encoding="utf-8")
    config = start_config()
    [backup] = _pre_migration_dirs(tmp_path)
    for index in range(12):
        (tmp_path / "config_backup" / f"config_extra_{index:02}.yaml").write_text("teams: {}\n", encoding="utf-8")
        os.utime(tmp_path / "config_backup" / f"config_extra_{index:02}.yaml")

    config.backup_config()

    assert len(list((tmp_path / "config_backup").glob("*.yaml"))) == 10
    assert YAML(typ="safe").load((backup / "config.yaml").read_text(encoding="utf-8"))["teams"]["1"]["team_system"] == 4
