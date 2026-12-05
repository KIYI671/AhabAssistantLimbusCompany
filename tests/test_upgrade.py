"""老用户升级后启动：旧写法换成现在的写法，原文件先备份，丢掉的内容写进日志。

旧文件一律从 YAML 文本读入：ruamel 往返模式把写作 0 的整数读成 int 的子类 ScalarInt，手写的 dict 测不到。
"""

from __future__ import annotations

import logging
import os
from pathlib import Path

import pytest

from module.config import cfg, theme_list
from module.config.legacy.migration_backup import back_up_before_migration

# 上游旧版的完整权重示例，含旧对照表里的全部关键词
LEGACY_WEIGHTS = (Path(__file__).parent / "fixtures" / "legacy_theme_pack_list.yaml").read_bytes()
# 体系下标的旧顺序是 烧伤 流血 震颤 破裂 呼吸 沉沦 充能 斩击 突刺 打击，呼吸在沉沦前面
LEGACY_CONFIG = """\
# 用户自己写的备注
config_version: 1794153600
teams:
  '1':
    team_system: 0
    opening_items_system: 0 # 开局饰品体系
    second_system_select: 0
    choose_opening_bonus: true
    opening_bonus: [1, 1, 0, 0, 1, 0, 0, 0, 0, 1]
    opening_bonus_level: [0, 1, 0, 0, 2, 0, 0, 0, 0, 1]
  '2':
    team_system: 4
    opening_items_system: 5
    second_system_select: 9
    choose_opening_bonus: true
    opening_bonus: [0, 1, 0, 0, 0, 0, 0, 0, 0, 1]
  '3':
    team_system: 3
    choose_opening_bonus: false
    opening_bonus: [1, 1, 1, 1, 1, 1, 1, 1, 1, 1]
    opening_bonus_level: [2, 2, 2, 2, 2, 2, 2, 2, 2, 2]
"""
LEGACY_TEAM_WEIGHTS = """\
theme_pack_list_cn:
  无归属: 0 # 道中打击建议
  未知: 0 # 没收录的主题包
  我自己加的: 3
theme_pack_list:
  my_pack: 1
"""


def _backups(root: Path) -> list[Path]:
    return list((root / "config_backup").glob("pre-migration-*"))


def _logged(caplog: pytest.LogCaptureFixture, level: int, containing: str = "") -> list[str]:
    return [r.getMessage() for r in caplog.records if r.levelno == level and containing in r.getMessage()]


def test_first_start_upgrades_old_files_once_and_keeps_the_originals(
    tmp_path: Path, start_config, start_theme_list, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.INFO, logger="AALC")
    originals = {
        "config.yaml": LEGACY_CONFIG.encode(),
        "theme_pack_list.yaml": LEGACY_WEIGHTS,
        "theme_pack_weight/theme_pack_weight_team_1.yaml": LEGACY_TEAM_WEIGHTS.encode(),
        "theme_pack_weight/theme_pack_weight_team_2.yaml": "format_version: 1\ntheme_pack_list_cn:\n  遗忘: 7\n".encode(),
    }
    (tmp_path / "theme_pack_weight").mkdir()
    for name, content in originals.items():
        (tmp_path / name).write_bytes(content)

    config = start_config()
    upgraded = start_theme_list()

    teams = [config.config.teams[number] for number in "123"]
    assert [(team.team_system, team.opening_items_system, team.second_system_select) for team in teams] == [
        ("burn", "burn", "burn"),
        ("poise", "sinking", "blunt"),
        ("rupture", "burn", "burn"),
    ]
    assert [team.opening_bonus for team in teams] == [
        [1, 2, 0, 0, 3, 0, 0, 0, 0, 2],
        [0, 1, 0, 0, 0, 0, 0, 0, 0, 1],
        [1, 1, 1, 1, 0, 0, 0, 0, 0, 0],
    ]
    # 没改过的旧默认值换成新默认值；用户改成的 0 保留
    assert upgraded.config == upgraded.default_config
    team_weights = upgraded.get_effective_weights(1, True)
    assert (team_weights["theme_pack_weights"][1002], team_weights["unknown_weight"]) == (0, 0)
    assert upgraded.get_effective_weights(2, True)["theme_pack_weights"][1001] == 7
    [backup] = _backups(tmp_path)
    assert {name: (backup / name).read_bytes() for name in originals} == originals
    # 队伍设置和主题包权重各记一次，多个权重文件合在一条里
    team_log, weights_log = _logged(caplog, logging.INFO, "pre-migration-")
    assert "队伍体系" in team_log and "星光加成" in team_log and "主题包权重" in weights_log
    assert all(str(backup) in message and "退回旧版" in message for message in (team_log, weights_log))
    # 完整的旧示例文件没有一个关键词被丢掉
    [dropped] = _logged(caplog, logging.WARNING)
    assert dropped.endswith("权重没有保留：my_pack、我自己加的")

    caplog.clear()
    config = start_config()
    start_theme_list()
    assert _logged(caplog, logging.INFO, "pre-migration-") + _logged(caplog, logging.WARNING) == []

    # 每日备份轮换删旧文件时不碰迁移前的副本
    for index in range(12):
        extra = tmp_path / "config_backup" / f"config_extra_{index:02}.yaml"
        extra.write_text("teams: {}\n", encoding="utf-8")
        os.utime(extra)
    config.backup_config()
    assert len(list((tmp_path / "config_backup").glob("*.yaml"))) == 10
    assert _backups(tmp_path) == [backup]
    assert (backup / "config.yaml").read_bytes() == originals["config.yaml"]


def test_files_in_the_current_format_are_neither_backed_up_nor_rewritten(
    tmp_path: Path, start_config, start_theme_list
) -> None:
    path = tmp_path / "theme_pack_list.yaml"
    path.write_text("theme_pack_weights:\n  1001: 4\n", encoding="utf-8")
    start_config()
    start_theme_list()
    marked = path.read_text(encoding="utf-8") + "# 手写备注\n"
    path.write_text(marked, encoding="utf-8")

    start_config()
    start_theme_list()

    assert path.read_text(encoding="utf-8") == marked
    assert _backups(tmp_path) == []


def test_restoring_from_a_legacy_daily_backup_keeps_what_was_read(tmp_path: Path, start_config) -> None:
    # config.yaml 为空时从最新的备份恢复；按创建时间取最新的，时间相同则按文件名，所以旧的叫 b
    (tmp_path / "config.yaml").write_text("", encoding="utf-8")
    (tmp_path / "config_backup").mkdir()
    (tmp_path / "config_backup" / "config_b.yaml").write_text("teams: {}\n", encoding="utf-8")
    (tmp_path / "config_backup" / "config_a.yaml").write_bytes(LEGACY_CONFIG.encode())

    start_config()

    [backup] = _backups(tmp_path)
    assert (backup / "config.yaml").read_bytes() == LEGACY_CONFIG.encode()


def test_backing_up_the_same_file_again_keeps_the_first_copy(tmp_path: Path) -> None:
    source = tmp_path / "config.yaml"
    for content in ("original", "rewritten"):
        source.write_text(content, encoding="utf-8")
        back_up_before_migration(tmp_path / "config_backup", {"config.yaml": source}, ["队伍体系"])

    [backup] = _backups(tmp_path)
    assert (backup / "config.yaml").read_text(encoding="utf-8") == "original"


def test_global_config_instances_stay_out_of_the_checkout() -> None:
    # 跑测试时 import module.config 不能升级开发者自己的配置
    checkout = Path(__file__).resolve().parents[1]
    paths = [cfg.config_path, cfg.backup_path, theme_list.theme_pack_list_path]
    paths += [theme_list.theme_pack_weight_path, theme_list.backup_path]

    assert [str(path) for path in paths if checkout in Path(path).resolve().parents] == []
