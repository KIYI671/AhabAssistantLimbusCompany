import pytest
from pydantic import ValidationError

from module.config import cfg
from module.config.config_typing import TeamSetting
from module.config.task_queue import DailyTask


def test_wrong_type_setting_values_are_rejected_instead_of_saved() -> None:
    config = cfg.config.model_copy(deep=True)
    daily = next(task for task in config.task_queue if isinstance(task, DailyTask))
    team = TeamSetting()

    with pytest.raises(ValidationError):
        daily.continuous_combat_max = "not-an-int"
    with pytest.raises(ValidationError):
        team.defense_for_solo_turns = "five"

    daily.continuous_combat_max = 0
    assert daily.continuous_combat_max == 1
