from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError
from ruamel.yaml import YAML

from module.config.config_typing import TeamSetting
from module.config.team_import_export import import_team_settings


@pytest.mark.parametrize(
    ("legacy", "expected"),
    [
        (
            {
                "choose_opening_bonus": True,
                "opening_bonus": [1, 1, 0, 0, 1, 0, 0, 0, 0, 1],
                "opening_bonus_level": [0, 1, 0, 0, 2, 0, 0, 0, 0, 1],
            },
            [1, 2, 0, 0, 3, 0, 0, 0, 0, 2],
        ),
        (
            {"choose_opening_bonus": True, "opening_bonus": [0, 1, 0, 0, 0, 0, 0, 0, 0, 1]},
            [0, 1, 0, 0, 0, 0, 0, 0, 0, 1],
        ),
        (
            {"choose_opening_bonus": False, "opening_bonus": [1] * 10, "opening_bonus_level": [2] * 10},
            [1, 1, 1, 1, 0, 0, 0, 0, 0, 0],
        ),
    ],
)
def test_legacy_two_field_opening_bonus_is_upcast(legacy: dict, expected: list[int]) -> None:
    assert TeamSetting(**legacy).opening_bonus == expected


def test_importing_legacy_team_file_keeps_plus_levels(tmp_path: Path) -> None:
    team_file = tmp_path / "team.yaml"
    YAML().dump(
        {
            "team_system": 1,
            "choose_opening_bonus": True,
            "opening_bonus": [1, 1, 1, 1, 0, 0, 0, 0, 0, 0],
            "opening_bonus_level": [2, 2, 1, 0, 0, 0, 0, 0, 0, 0],
        },
        team_file,
    )

    team_setting, _, errors = import_team_settings(str(team_file), 1)

    assert errors == []
    assert team_setting is not None
    assert team_setting.opening_bonus == [3, 3, 2, 1, 0, 0, 0, 0, 0, 0]


@pytest.mark.parametrize(
    "opening_bonus",
    [
        [1] * 9,
        [1] * 11,
        [4, 0, 0, 0, 0, 0, 0, 0, 0, 0],
        [-1, 0, 0, 0, 0, 0, 0, 0, 0, 0],
    ],
)
def test_opening_bonus_outside_grid_or_level_range_is_rejected(opening_bonus: list[int]) -> None:
    with pytest.raises(ValidationError):
        TeamSetting(opening_bonus=opening_bonus)
