from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError
from ruamel.yaml import YAML

from module.config.config_typing import TeamSetting
from module.config.team_import_export import import_team_settings

SYSTEM_FIELDS = ("team_system", "opening_items_system", "second_system_select")


@pytest.mark.parametrize(
    ("legacy_index", "system"),
    [(0, "burn"), (3, "rupture"), (4, "poise"), (5, "sinking"), (9, "blunt")],
)
@pytest.mark.parametrize("field", SYSTEM_FIELDS)
def test_legacy_system_index_is_read_as_system_key(field: str, legacy_index: int, system: str) -> None:
    # 旧配置按 烧伤 流血 震颤 破裂 呼吸 沉沦 充能 斩击 突刺 打击 存下标，呼吸在沉沦前面
    assert getattr(TeamSetting(**{field: legacy_index}), field) == system


@pytest.mark.parametrize("field", SYSTEM_FIELDS)
def test_system_fields_default_to_burn(field: str) -> None:
    assert getattr(TeamSetting(), field) == "burn"


@pytest.mark.parametrize("value", [10, -1, "general", "Poise"])
@pytest.mark.parametrize("field", SYSTEM_FIELDS)
def test_unknown_system_is_rejected(field: str, value: object) -> None:
    with pytest.raises(ValidationError):
        TeamSetting(**{field: value})


def test_importing_legacy_team_file_keeps_chosen_systems(tmp_path: Path) -> None:
    team_file = tmp_path / "team.yaml"
    YAML().dump({"team_system": 4, "opening_items_system": 5, "second_system_select": 6}, team_file)

    team_setting, _, errors = import_team_settings(str(team_file), 1)

    assert errors == []
    assert team_setting is not None
    assert (team_setting.team_system, team_setting.opening_items_system, team_setting.second_system_select) == (
        "poise",
        "sinking",
        "charge",
    )


def test_start_upgrades_index_zero_written_in_config_yaml(tmp_path: Path, start_config) -> None:
    # ruamel 往返模式把写作 0 的整数读成 int 的子类 ScalarInt，手写的 dict 测不到
    (tmp_path / "config.yaml").write_text(
        "config_version: 1794153600\n"
        "teams:\n"
        "  '1':\n"
        "    team_system: 0\n"
        "    opening_items_system: 0 # 开局饰品体系\n"
        "    second_system_select: 0\n",
        encoding="utf-8",
    )

    team = start_config().config.teams["1"]

    assert [getattr(team, field) for field in SYSTEM_FIELDS] == ["burn", "burn", "burn"]
    [backup] = (tmp_path / "config_backup").glob("pre-migration-*")
    assert "team_system: 0" in (backup / "config.yaml").read_text(encoding="utf-8")


@pytest.mark.parametrize("text", ["false", "&flag false"])
def test_boolean_in_yaml_is_not_read_as_system_index(text: str) -> None:
    # 带锚点的布尔值读出来是 ScalarBoolean，它是 int 的子类但不是 bool 的子类
    with pytest.raises(ValidationError):
        TeamSetting(**YAML().load(f"team_system: {text}\n"))
