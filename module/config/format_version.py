"""队伍导出文件和主题包权重文件的格式版本号：读入时逐级升级到现在的版本，认不出的版本直接拒绝。"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any

FORMAT_VERSION_KEY = "format_version"


class UnsupportedFormatError(ValueError):
    def __init__(self, found: object, current: int):
        super().__init__(f"这是新版 AALC 写的文件（格式版本 {found}，本程序最高支持 {current}），请先升级 AALC")


def check_format_version(data: Mapping[str, Any], current: int) -> int:
    """返回 data 的版本号，没有版本号算 0；比 current 新或看不懂时抛 UnsupportedFormatError。"""
    version = data.get(FORMAT_VERSION_KEY, 0)
    if type(version) is not int or not 0 <= version <= current:
        raise UnsupportedFormatError(version, current)
    return version


def upgrade_to_current(data: Mapping[str, Any], upgrades: Sequence[Callable[[dict], dict]]) -> dict[str, Any]:
    """upgrades[n] 把版本 n 升到 n + 1，所以现在的版本号等于步数。返回值不带版本号。"""
    version = check_format_version(data, len(upgrades))
    result = {key: value for key, value in data.items() if key != FORMAT_VERSION_KEY}
    for upgrade in upgrades[version:]:
        result = upgrade(result)
    return result
