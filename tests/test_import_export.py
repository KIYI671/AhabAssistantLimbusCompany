"""队伍文件和主题包权重文件的导入导出：旧版的能升级，新版的不动，导出的能原样导回。"""

from __future__ import annotations

import base64
import logging
from pathlib import Path

import pytest
from pydantic import ValidationError
from ruamel.yaml import YAML

from module.config.config_typing import TeamSetting
from module.config.format_version import UnsupportedFormatError, check_format_version
from module.config.team_import_export import apply_team_settings, export_team_settings, import_team_settings
from module.config.theme_pack_import_export import (
    export_theme_pack_weight,
    import_theme_pack_weight,
    import_theme_pack_weight_from_base64,
)
from module.game_data.keywords import AttackType

NEWER_WEIGHTS = "format_version: 3\ntheme_pack_weights:\n  1001: 7\n"


def _file(path: Path, text: str) -> str:
    path.parent.mkdir(exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return str(path)


def _load(path: Path | str) -> dict:
    return YAML(typ="safe").load(Path(path).read_text(encoding="utf-8"))


@pytest.mark.parametrize("header", ["", "format_version: 1\n"], ids=["no version", "version 1"])
def test_legacy_team_file_is_upgraded_with_its_weights(
    tmp_path: Path, start_theme_list, team_config, header: str
) -> None:
    theme_list = start_theme_list()
    exported = _file(
        tmp_path / "old.yaml",
        header + "team_system: 4\n"
        "opening_items_system: 5\n"
        "second_system_select: 6\n"
        "choose_opening_bonus: true\n"
        "opening_bonus: [1, 1, 1, 1, 0, 0, 0, 0, 0, 0]\n"
        "opening_bonus_level: [2, 2, 1, 0, 0, 0, 0, 0, 0, 0]\n"
        "custom_theme_pack_weight:\n"
        "  theme_pack_list_cn:\n"
        "    遗忘: 7\n",
    )

    team, weights, errors = import_team_settings(exported, 1)
    apply_team_settings(1, team, weights)

    applied = team_config.config.teams["1"]
    assert errors == []
    assert (applied.team_system, applied.opening_items_system, applied.second_system_select) == (
        "poise",
        "sinking",
        "charge",
    )
    assert applied.opening_bonus == [3, 3, 2, 1, 0, 0, 0, 0, 0, 0]
    saved = _load(theme_list.build_team_weight_path(1))
    assert (saved["format_version"], saved["theme_pack_weights"][1001]) == (2, 7)


# 目标队伍原来的权重：1001 是 9，优选阈值 3，unknown_weight -2
@pytest.mark.parametrize(
    ("imported", "weights", "scalars"),
    [
        ("theme_pack_list:\n  outcast: 5", {1002: 5}, {}),
        ("theme_pack_list_cn:\n  无归属: 0 # 道中打击建议\n  未知: 0", {1002: 0}, {"unknown_weight": 0}),
        ("theme_pack_list_cn:\n  遗忘: 3", {1001: 3}, {}),
        ("theme_pack_list_hard:\n  line: 7", dict.fromkeys((1108, 1109, 1110, 1111, 1112, 1118), 7), {}),
        ("theme_pack_list_hard_cn:\n  暴食: 4", {1031: 4}, {}),  # 上游用的旧关键词
        ("theme_pack_list:\n  unknown: 3", {}, {"unknown_weight": 3}),
        ("theme_pack_list:\n  forgot: 1\ntheme_pack_list_cn:\n  遗忘: 2", {1001: 2}, {}),  # 中文改过的优先
        ("theme_pack_list:\n  forgot: 5\ntheme_pack_list_cn:\n  遗忘: 9", {1001: 5}, {}),  # 9 是原值，没改过
        ("theme_pack_weights:\n  1001: 3\n  '1002': 4", {1001: 3, 1002: 4}, {}),
        ("unknown_weight: 0\ntheme_pack_weights:\n  1002: 0 # 无归属", {1002: 0}, {"unknown_weight": 0}),
        ("preferred_thresholds: 0 # 优选阈值", {}, {"preferred_thresholds": 0}),
        ("preferred_thresholds: 6\nunknown_weight: -9", {}, {"preferred_thresholds": 6, "unknown_weight": -9}),
        ("theme_pack_list_cn:\n  遗忘: 2\ntheme_pack_weights:\n  1001: 8", {1001: 8}, {}),  # ID 键优先
        ("unknown_weight: -9\ntheme_pack_list_cn:\n  未知: 3", {}, {"unknown_weight": -9}),
        ("format_version: 2\ntheme_pack_list_cn:\n  遗忘: 7", {}, {}),  # 标了新版本号就不按旧分段读
        ("theme_pack_weights:\n  9999: 1\n  1501: 1\n  abc: 1\ntheme_pack_list:\n  not_a_pack: 1\nextra: 1", {}, {}),
        ("preferred_thresholds: '3'\nunknown_weight: 2.5\ntheme_pack_weights:\n  1001: [1]\n  1002:", {}, {}),
        ("unknown_weight: true\ntheme_pack_weights:\n  1002: true", {}, {}),
        ("unknown_weight: &a true\ntheme_pack_weights:\n  1002: &b true", {}, {}),
    ],
)
def test_imported_weights_are_applied_on_top_of_the_team_weights(
    tmp_path: Path, start_theme_list, team_config, imported: str, weights: dict, scalars: dict
) -> None:
    theme_list = start_theme_list()
    target = _file(
        Path(theme_list.build_team_weight_path(1)),
        "format_version: 2\npreferred_thresholds: 3\nunknown_weight: -2\ntheme_pack_weights:\n  1001: 9\n",
    )
    before = theme_list.load_weights(target)

    assert import_theme_pack_weight(_file(tmp_path / "import.yaml", imported), 1)

    packs = {**before["theme_pack_weights"], **weights}
    assert theme_list.load_weights(target) == {**before, **scalars, "theme_pack_weights": packs}


def test_exported_files_are_versioned_and_import_back_unchanged(tmp_path: Path, start_theme_list, team_config) -> None:
    theme_list = start_theme_list()
    team_config.config.teams["1"] = TeamSetting(team_system=AttackType.PIERCE, remark_name="突刺队")
    weights = {**theme_list.config, "theme_pack_weights": {**theme_list.config["theme_pack_weights"], 1001: 9}}
    theme_list.save_config(path=theme_list.build_team_weight_path(1), config_data=weights)
    team_file, weight_file = tmp_path / "team.yaml", tmp_path / "weights.yaml"

    assert export_team_settings(1, str(team_file))
    assert export_theme_pack_weight(1, str(weight_file))
    team, embedded, errors = import_team_settings(str(team_file), 2)
    apply_team_settings(2, team, embedded)
    assert import_theme_pack_weight(str(weight_file), 3)

    exported = _load(team_file)
    assert (exported["format_version"], exported["custom_theme_pack_weight"]["format_version"]) == (2, 2)
    assert _load(weight_file)["format_version"] == 2
    assert (exported["team_system"], errors) == ("pierce", [])
    assert team_config.config.teams["2"] == team_config.config.teams["1"]
    assert [theme_list.get_effective_weights(number, True) for number in (2, 3)] == [weights, weights]


def test_imports_from_a_newer_aalc_are_rejected(tmp_path: Path, start_theme_list, team_config) -> None:
    theme_list = start_theme_list()
    theme_list.create_team_weight_config(1)
    target = Path(theme_list.build_team_weight_path(1))
    before = target.read_bytes()
    newer_team = "format_version: 3\nteam_system: poise\n"
    newer_embedded = "format_version: 2\ncustom_theme_pack_weight:\n  format_version: 3\n"

    for content in (newer_team, newer_embedded):
        with pytest.raises(UnsupportedFormatError, match="这是新版 AALC 写的文件"):
            import_team_settings(_file(tmp_path / "team.yaml", content), 1)
    with pytest.raises(UnsupportedFormatError):
        import_theme_pack_weight(_file(tmp_path / "weights.yaml", NEWER_WEIGHTS), 1)
    with pytest.raises(UnsupportedFormatError):
        import_theme_pack_weight_from_base64(base64.b64encode(NEWER_WEIGHTS.encode()).decode("ascii"), 1)

    assert target.read_bytes() == before


def test_weight_files_from_a_newer_aalc_are_ignored_and_never_overwritten(
    tmp_path: Path, start_theme_list, caplog: pytest.LogCaptureFixture
) -> None:
    global_path = _file(tmp_path / "theme_pack_list.yaml", NEWER_WEIGHTS)
    team_path = _file(tmp_path / "theme_pack_weight" / "theme_pack_weight_team_1.yaml", NEWER_WEIGHTS)
    original = Path(team_path).read_bytes()

    theme_list = start_theme_list()

    warnings = [record for record in caplog.records if record.levelno >= logging.WARNING]
    assert [record.levelno for record in warnings] == [logging.WARNING, logging.WARNING]
    assert global_path in warnings[0].getMessage() and team_path in warnings[1].getMessage()
    assert theme_list.config == theme_list.default_config
    assert theme_list.load_weights(team_path) is None
    assert theme_list.get_effective_weights(1, True) == theme_list.default_config
    with pytest.raises(UnsupportedFormatError):
        theme_list.save_config(path=team_path, config_data=theme_list.config)
    # 队伍改编号时，读不了的文件原样跟着走
    theme_list.set_team_weight_config_from_team(2, 1)
    copies = (global_path, team_path, theme_list.build_team_weight_path(2))
    assert [Path(path).read_bytes() for path in copies] == [original] * 3


@pytest.mark.parametrize(
    ("content", "reason"),
    [("", "文件为空"), ("format_version: 2\nteam_number: 很多\n", "team_number"), ("team_system: [\n", "line")],
    ids=["empty", "invalid value", "broken yaml"],
)
def test_unreadable_team_file_reports_why(tmp_path: Path, content: str, reason: str) -> None:
    team, weights, [error] = import_team_settings(_file(tmp_path / "bad.yaml", content), 1)

    assert (team, weights) == (None, None)
    assert reason in error


@pytest.mark.parametrize(
    "text",
    [
        "team_system: 10",
        "opening_items_system: -1",
        "second_system_select: general",
        "team_system: Poise",
        "team_system: false",
        "team_system: &flag false",  # 带锚点的布尔值读成 ScalarBoolean，是 int 的子类但不是 bool 的子类
        f"opening_bonus: {[1] * 9}",
        f"opening_bonus: {[1] * 11}",
        f"opening_bonus: {[4] * 10}",
        f"opening_bonus: {[-1] * 10}",
    ],
)
def test_invalid_team_values_are_rejected(text: str) -> None:
    with pytest.raises(ValidationError):
        TeamSetting(**YAML().load(text))


@pytest.mark.parametrize(
    ("scalar", "accepted"),
    # ruamel 往返模式把 02 和 &v 2 读成 int 的子类 ScalarInt
    [("2", True), ("02", True), ("&v 2", True), ("true", False), ("&v true", False), ("2.0", False), ("'2'", False)],
)
def test_format_version_must_be_an_integer_however_yaml_spells_it(scalar: str, accepted: bool) -> None:
    try:
        version = check_format_version(YAML().load(f"format_version: {scalar}"), 2)
    except UnsupportedFormatError:
        version = None

    assert version == (2 if accepted else None)
