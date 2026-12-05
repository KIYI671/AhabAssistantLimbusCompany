from module.config.config_typing import TeamSetting
from module.game_data.keywords import EGO_GIFT_KEYWORDS, KEYWORD_NAMES, TEAM_SYSTEMS, AttackType, General, StatusKeyword
from module.game_data.sinners import SINNER_BY_KEY, SINNERS


def test_sinners_carry_their_in_game_number_and_formation_slot() -> None:
    # TeamSetting.chosen_sinners / sinner_order 是 12 位列表，按编队界面格子顺序；10 号是但丁，没有格子
    assert [sinner.slot for sinner in SINNERS] == list(range(12))
    assert 10 not in {sinner.number for sinner in SINNERS}
    keys = ("YiSang", "Meursault", "Rodion", "Sinclair", "Gregor")
    assert [(SINNER_BY_KEY[key].number, SINNER_BY_KEY[key].slot) for key in keys] == [
        (1, 0), (5, 4), (9, 8), (11, 9), (13, 11),
    ]  # fmt: skip


def test_gift_keywords_follow_the_game_and_all_but_general_are_team_systems() -> None:
    assert [str(keyword) for keyword in EGO_GIFT_KEYWORDS] == [
        "burn", "bleed", "tremor", "rupture", "sinking", "poise", "charge",
        "slash", "pierce", "blunt", "general",
    ]  # fmt: skip
    assert set(TEAM_SYSTEMS) == set(StatusKeyword) | set(AttackType) == set(EGO_GIFT_KEYWORDS) - {General.GENERAL}
    assert set(KEYWORD_NAMES) == set(EGO_GIFT_KEYWORDS)
    assert KEYWORD_NAMES[StatusKeyword.POISE].zh == "呼吸法"
    assert TeamSetting().team_system == "burn"
