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
    slot: int

    @property
    def row(self) -> int:
        return self.slot // STARLIGHT_GRID_COLUMNS

    @property
    def column(self) -> int:
        return self.slot % STARLIGHT_GRID_COLUMNS


# 顺序即 TeamSetting.opening_bonus 的下标，也是游戏内 2x5 网格的阅读顺序
STARLIGHT_BONUSES: tuple[StarlightBonusSpec, ...] = tuple(StarlightBonusSpec(slot) for slot in range(10))
