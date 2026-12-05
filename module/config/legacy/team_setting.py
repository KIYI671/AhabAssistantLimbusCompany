"""旧版队伍设置（config.yaml 里的队伍与旧版导出的队伍文件）升级成现在的字段。

这里不 import 现在的业务常量：旧顺序和字段名按迁移发生时的样子冻结。
"""

from __future__ import annotations

from typing import Any

from module.config.yaml_values import is_int

# 旧格式存体系下标，顺序是呼吸法在沉沦前面，与游戏顺序不同
SYSTEM_INDEX_ORDER: tuple[str, ...] = (
    "burn",
    "bleed",
    "tremor",
    "rupture",
    "poise",
    "sinking",
    "charge",
    "slash",
    "pierce",
    "blunt",
)
SYSTEM_FIELDS: tuple[str, ...] = ("team_system", "opening_items_system", "second_system_select")


def _upgrade_system_index(data: dict[str, Any]) -> dict[str, Any]:
    data = dict(data)
    for field in SYSTEM_FIELDS:
        index = data.get(field)
        if is_int(index) and index in range(len(SYSTEM_INDEX_ORDER)):
            data[field] = SYSTEM_INDEX_ORDER[index]
    return data


def _upgrade_opening_bonus(data: dict[str, Any]) -> dict[str, Any]:
    # 旧格式：choose_opening_bonus 开关 + opening_bonus 0/1 勾选 + opening_bonus_level 加号档位
    if "choose_opening_bonus" not in data:
        return data
    data = dict(data)
    chosen = data.pop("choose_opening_bonus")
    selected = data.get("opening_bonus")
    plus_levels = data.pop("opening_bonus_level", None)
    if not chosen or selected is None:
        data.pop("opening_bonus", None)
        return data
    if plus_levels is None:
        plus_levels = [0] * len(selected)
    data["opening_bonus"] = [bonus * (level + 1) for bonus, level in zip(selected, plus_levels)]
    return data


def upgrade_team_setting(data: dict[str, Any]) -> dict[str, Any]:
    return _upgrade_opening_bonus(_upgrade_system_index(data))


def legacy_team_setting_parts(data: dict[str, Any]) -> set[str]:
    """data 里还是旧格式、会被升级的部分。"""
    upgrades = {"team_system": _upgrade_system_index, "opening_bonus": _upgrade_opening_bonus}
    return {part for part, upgrade in upgrades.items() if upgrade(data) != data}
