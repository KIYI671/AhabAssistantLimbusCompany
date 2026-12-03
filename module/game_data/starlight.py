from dataclasses import dataclass
from enum import IntEnum

STARLIGHT_GRID_COLUMNS = 5


class StarlightLevel(IntEnum):
    NONE = 0
    BASE = 1
    PLUS = 2
    PLUS_PLUS = 3


@dataclass(frozen=True)
class StarlightBonusSpec:
    key: str
    slot: int
    base_cost: int

    @property
    def row(self) -> int:
        return self.slot // STARLIGHT_GRID_COLUMNS

    @property
    def column(self) -> int:
        return self.slot % STARLIGHT_GRID_COLUMNS


# 顺序即 TeamSetting.opening_bonus 的下标，也是游戏内 2x5 网格的阅读顺序
STARLIGHT_BONUSES: tuple[StarlightBonusSpec, ...] = tuple(
    StarlightBonusSpec(key, slot, cost)
    for slot, (key, cost) in enumerate(
        [
            ("star_of_the_beginning", 10),
            ("cumulating_starcloud", 10),
            ("interstellar_travel", 20),
            ("star_shower", 20),
            ("binary_star_shop", 30),
            ("moon_star_shop", 30),
            ("favor_of_the_nebulae", 40),
            ("starlight_guidance", 40),
            ("chance_comet", 50),
            ("perfected_possibility", 60),
        ]
    )
)
