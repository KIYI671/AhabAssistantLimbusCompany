from __future__ import annotations

import pytest

from module.game_data.sinners import SINNER_BY_KEY, SINNERS


@pytest.mark.parametrize(
    ("key", "number", "slot"),
    [("YiSang", 1, 0), ("Meursault", 5, 4), ("Rodion", 9, 8), ("Sinclair", 11, 9), ("Gregor", 13, 11)],
)
def test_sinners_carry_their_in_game_number_and_formation_slot(key: str, number: int, slot: int) -> None:
    # 10 号是但丁，编队里没有他的格子
    sinner = SINNER_BY_KEY[key]
    assert (sinner.number, sinner.slot) == (number, slot)


def test_team_lists_store_each_sinner_at_its_slot() -> None:
    # TeamSetting.chosen_sinners / sinner_order 是 12 位列表，按编队界面格子顺序
    assert [sinner.slot for sinner in SINNERS] == list(range(12))
    assert 10 not in {sinner.number for sinner in SINNERS}
