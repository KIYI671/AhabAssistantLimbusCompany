import pytest
from pydantic import ValidationError

from module.config import cfg
from module.config.config_typing import TeamSetting


def test_wrong_type_setting_values_are_rejected_instead_of_saved() -> None:
    config = cfg.config.model_copy(deep=True)
    team = TeamSetting()

    with pytest.raises(ValidationError):
        config.use_continuous_combat_select = "not-an-int"
    with pytest.raises(ValidationError):
        team.defense_for_solo_turns = "five"

    config.use_continuous_combat_select = 0
    assert config.use_continuous_combat_select == 1
