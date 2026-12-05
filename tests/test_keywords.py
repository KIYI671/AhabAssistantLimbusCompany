import io

from ruamel.yaml import YAML

from module.config.config_typing import TeamSetting
from module.game_data.keywords import (
    EGO_GIFT_KEYWORDS,
    KEYWORD_NAMES,
    TEAM_SYSTEMS,
    AttackType,
    General,
    StatusKeyword,
)


def test_gift_keyword_buttons_follow_the_game_order() -> None:
    assert [str(keyword) for keyword in EGO_GIFT_KEYWORDS] == [
        "burn", "bleed", "tremor", "rupture", "sinking", "poise", "charge",
        "slash", "pierce", "blunt", "general",
    ]  # fmt: skip


def test_status_keywords_and_attack_types_are_gift_keywords_but_general_is_not_a_team_system() -> None:
    assert set(TEAM_SYSTEMS) == set(StatusKeyword) | set(AttackType)
    assert General.GENERAL in EGO_GIFT_KEYWORDS
    assert General.GENERAL not in TEAM_SYSTEMS


def test_every_gift_keyword_has_names_for_display_and_ocr() -> None:
    assert set(KEYWORD_NAMES) == set(EGO_GIFT_KEYWORDS)
    assert KEYWORD_NAMES[StatusKeyword.POISE].zh == "呼吸法"


def test_team_setting_with_keyword_saves_to_yaml_as_plain_text() -> None:
    stream = io.StringIO()
    YAML().dump(TeamSetting(team_system=AttackType.PIERCE).model_dump(), stream)
    assert "team_system: pierce\n" in stream.getvalue()
