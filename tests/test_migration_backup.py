from __future__ import annotations

import logging
import os
import shutil
from pathlib import Path

import pytest
from ruamel.yaml import YAML

from module.config.legacy.migration_backup import back_up_before_migration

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


@pytest.fixture
def logged(caplog: pytest.LogCaptureFixture):
    """返回到目前为止某个级别记下的日志。"""
    caplog.set_level(logging.INFO, logger="AALC")

    def messages(level: int) -> list[str]:
        return [record.getMessage() for record in caplog.records if record.levelno == level]

    return messages


def _upgrade_logs(logged) -> list[str]:
    return [message for message in logged(logging.INFO) if "pre-migration-" in message]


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


def test_first_start_after_upgrade_keeps_the_original_files_and_logs_it(
    tmp_path: Path, start_config, start_theme_list, logged
) -> None:
    originals = _write_legacy_files(tmp_path)

    config = start_config()
    start_theme_list()

    team = config.config.teams["1"]
    assert (team.team_system, team.opening_bonus[:2]) == ("poise", [3, 1])
    [backup] = _pre_migration_dirs(tmp_path)
    assert {name: (backup / name).read_bytes() for name in originals} == originals
    # 队伍设置和主题包权重各记一次，多个权重文件合在一条里
    team_log, weights_log = _upgrade_logs(logged)
    assert "队伍体系" in team_log and "星光加成" in team_log
    assert "主题包权重" in weights_log
    for message in (team_log, weights_log):
        assert str(backup) in message and "退回旧版" in message
    [dropped] = logged(logging.WARNING)
    assert "my_pack、我自己加的" in dropped


def test_later_starts_neither_back_up_nor_log_again(
    tmp_path: Path, start_config, start_theme_list, logged, caplog: pytest.LogCaptureFixture
) -> None:
    _write_legacy_files(tmp_path)
    start_config()
    start_theme_list()
    caplog.clear()

    start_config()
    start_theme_list()

    assert len(_pre_migration_dirs(tmp_path)) == 1
    assert (_upgrade_logs(logged), logged(logging.WARNING)) == ([], [])


def test_current_format_files_are_not_backed_up(tmp_path: Path, start_config, start_theme_list, logged) -> None:
    (tmp_path / "theme_pack_list.yaml").write_text("theme_pack_weights:\n  1001: 4\n", encoding="utf-8")
    start_config()
    start_theme_list()
    start_config()

    assert _pre_migration_dirs(tmp_path) == []
    assert _upgrade_logs(logged) == []


def test_backing_up_the_same_file_again_keeps_the_first_copy(tmp_path: Path) -> None:
    source = tmp_path / "config.yaml"
    for content in ("original", "rewritten"):
        source.write_text(content, encoding="utf-8")
        back_up_before_migration(tmp_path / "config_backup", {"config.yaml": source}, ["队伍体系"])

    [backup] = _pre_migration_dirs(tmp_path)
    assert (backup / "config.yaml").read_text(encoding="utf-8") == "original"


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
