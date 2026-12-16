from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError
from ruamel.yaml import YAML

from module.config.config_typing import ConfigModel, TeamSetting
from module.config.task_queue import DailyTask

EXAMPLE_PATH = Path(__file__).resolve().parents[1] / "assets" / "config" / "config.example.yaml"


def test_wrong_type_setting_values_are_rejected_instead_of_saved() -> None:
    config = ConfigModel(**YAML().load(EXAMPLE_PATH.read_text(encoding="utf-8")))
    daily = next(task for task in config.task_queue if isinstance(task, DailyTask))
    team = TeamSetting()

    with pytest.raises(ValidationError):
        daily.continuous_combat_max = "not-an-int"
    with pytest.raises(ValidationError):
        team.defense_for_solo_turns = "five"

    daily.continuous_combat_max = 0
    assert daily.continuous_combat_max == 1
