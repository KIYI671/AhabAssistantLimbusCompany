from __future__ import annotations

import base64
import logging
from pathlib import Path

import pytest
from ruamel.yaml import YAML

from module.config.config_typing import TeamSetting
from module.config.format_version import UnsupportedFormatError, check_format_version
from module.config.team_import_export import apply_team_settings, export_team_settings, import_team_settings
from module.config.theme_pack_import_export import (
    export_theme_pack_weight,
    import_theme_pack_weight,
    import_theme_pack_weight_from_base64,
)


def _load(path: Path | str) -> dict:
    return YAML(typ="safe").load(Path(path).read_text(encoding="utf-8"))


def _dump(path: Path, data: dict) -> Path:
    with path.open("w", encoding="utf-8") as file:
        YAML().dump(data, file)
    return path


NEWER_WEIGHTS = {"format_version": 3, "theme_pack_weights": {1001: 7}}


def test_exported_team_file_is_versioned_and_imports_back(tmp_path: Path, start_theme_list, team_config) -> None:
    theme_list = start_theme_list()
    team_config.config.teams["1"] = TeamSetting(team_system="poise", remark_name="呼吸队")
    theme_list.create_team_weight_config(1)
    exported = tmp_path / "export.yaml"

    assert export_team_settings(1, str(exported))
    data = _load(exported)
    team_setting, weights, errors = import_team_settings(str(exported), 2)

    assert data["format_version"] == 2
    assert data["custom_theme_pack_weight"]["format_version"] == 2
    assert errors == []
    assert (team_setting.team_system, team_setting.remark_name) == ("poise", "呼吸队")
    assert weights["theme_pack_weights"][1001] == theme_list.config["theme_pack_weights"][1001]


@pytest.mark.parametrize("version", [{}, {"format_version": 1}], ids=["no version", "version 1"])
def test_old_team_export_applies_with_its_legacy_weights(
    tmp_path: Path, start_theme_list, team_config, version: dict
) -> None:
    theme_list = start_theme_list()
    weights_data = {**version, "theme_pack_list_cn": {"遗忘": 7}}
    exported = _dump(tmp_path / "old.yaml", {**version, "team_system": 4, "custom_theme_pack_weight": weights_data})

    team_setting, weights, _ = import_team_settings(str(exported), 1)
    apply_team_settings(1, team_setting, weights)

    saved = _load(theme_list.build_team_weight_path(1))
    assert team_config.config.teams["1"].team_system == "poise"
    assert (saved["format_version"], saved["theme_pack_weights"][1001]) == (2, 7)


@pytest.mark.parametrize(
    "content",
    [
        {"format_version": 3, "team_system": "poise"},
        {"format_version": 2, "team_system": "poise", "custom_theme_pack_weight": NEWER_WEIGHTS},
    ],
    ids=["team file", "embedded weights"],
)
def test_team_export_from_newer_aalc_is_rejected(tmp_path: Path, content: dict) -> None:
    exported = _dump(tmp_path / "new.yaml", content)

    with pytest.raises(UnsupportedFormatError, match="这是新版 AALC 写的文件"):
        import_team_settings(str(exported), 1)


@pytest.mark.parametrize("as_code", [False, True], ids=["file", "config code"])
def test_theme_pack_import_from_newer_aalc_is_rejected(
    tmp_path: Path, start_theme_list, team_config, as_code: bool
) -> None:
    theme_list = start_theme_list()
    theme_list.create_team_weight_config(1)
    before = Path(theme_list.build_team_weight_path(1)).read_bytes()
    source = _dump(tmp_path / "new.yaml", NEWER_WEIGHTS)

    with pytest.raises(UnsupportedFormatError):
        if as_code:
            import_theme_pack_weight_from_base64(base64.b64encode(source.read_bytes()).decode("ascii"), 1)
        else:
            import_theme_pack_weight(str(source), 1)

    assert Path(theme_list.build_team_weight_path(1)).read_bytes() == before


def test_exported_theme_pack_weight_is_versioned(tmp_path: Path, start_theme_list, team_config) -> None:
    start_theme_list().create_team_weight_config(1)
    exported = tmp_path / "weights.yaml"

    assert export_theme_pack_weight(1, str(exported))
    assert _load(exported)["format_version"] == 2


def test_versioned_weights_are_not_read_as_legacy(tmp_path: Path, start_theme_list) -> None:
    _dump(tmp_path / "theme_pack_list.yaml", {"format_version": 2, "theme_pack_list_cn": {"遗忘": 7}})

    theme_list = start_theme_list()

    assert theme_list.config["theme_pack_weights"][1001] == theme_list.default_config["theme_pack_weights"][1001]


def test_startup_does_not_rewrite_current_weight_files(tmp_path: Path, start_theme_list) -> None:
    start_theme_list()
    path = tmp_path / "theme_pack_list.yaml"
    marked = path.read_text(encoding="utf-8") + "# 手写备注\n"
    path.write_text(marked, encoding="utf-8")

    start_theme_list()

    assert path.read_text(encoding="utf-8") == marked


def test_weight_files_from_newer_aalc_are_left_untouched(
    tmp_path: Path, start_theme_list, caplog: pytest.LogCaptureFixture
) -> None:
    global_path = _dump(tmp_path / "theme_pack_list.yaml", NEWER_WEIGHTS)
    (tmp_path / "theme_pack_weight").mkdir()
    team_path = _dump(tmp_path / "theme_pack_weight" / "theme_pack_weight_team_1.yaml", NEWER_WEIGHTS)
    before = (global_path.read_bytes(), team_path.read_bytes())

    theme_list = start_theme_list()

    [global_warning, team_warning] = [record for record in caplog.records if record.levelno >= logging.WARNING]
    assert (global_warning.levelno, team_warning.levelno) == (logging.WARNING, logging.WARNING)
    assert str(global_path) in global_warning.getMessage()
    assert str(team_path) in team_warning.getMessage()
    assert theme_list.config == theme_list.default_config
    assert theme_list.load_weights(str(team_path)) is None
    assert theme_list.get_effective_weights(1, True) == theme_list.default_config
    with pytest.raises(UnsupportedFormatError):
        theme_list.save_config(path=str(team_path), config_data=theme_list.config)
    assert (global_path.read_bytes(), team_path.read_bytes()) == before


def test_renumbering_teams_moves_a_newer_weight_file_as_is(tmp_path: Path, start_theme_list) -> None:
    theme_list = start_theme_list()
    source = Path(theme_list.build_team_weight_path(2))
    source.parent.mkdir()
    _dump(source, NEWER_WEIGHTS)

    theme_list.set_team_weight_config_from_team(1, 2)

    assert Path(theme_list.build_team_weight_path(1)).read_bytes() == source.read_bytes()


@pytest.mark.parametrize(
    ("content", "reason"),
    [("", "文件为空"), ("format_version: 2\nteam_number: 很多\n", "team_number"), ("team_system: [\n", "line")],
    ids=["empty", "invalid value", "broken yaml"],
)
def test_unreadable_team_export_reports_why(tmp_path: Path, content: str, reason: str) -> None:
    exported = tmp_path / "bad.yaml"
    exported.write_text(content, encoding="utf-8")

    team_setting, weights, [error] = import_team_settings(str(exported), 1)

    assert (team_setting, weights) == (None, None)
    assert reason in error


@pytest.mark.parametrize("scalar", ["2", "02", "&v 2"])
def test_version_number_is_accepted_however_yaml_spells_it(scalar: str) -> None:
    # ruamel 往返模式把后两种写法读成 int 的子类 ScalarInt
    assert check_format_version(YAML().load(f"format_version: {scalar}"), 2) == 2


@pytest.mark.parametrize("scalar", ["true", "&v true", "2.0", "'2'"])
def test_non_integer_version_is_rejected(scalar: str) -> None:
    with pytest.raises(UnsupportedFormatError):
        check_format_version(YAML().load(f"format_version: {scalar}"), 2)
