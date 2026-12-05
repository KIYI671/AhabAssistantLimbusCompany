"""主题包权重配置：按游戏主题包 ID 存权重。"""

from __future__ import annotations

import copy
from collections.abc import Mapping
from functools import partial
from typing import Any

from ruamel.yaml import YAML

from module import THEME_PACK_LIST_EXAMPLE_PATH
from module.config.format_version import current_version, upgrade_to_current
from module.config.legacy.theme_pack_weights import upgrade_theme_pack_weights

WEIGHTS_KEY = "theme_pack_weights"
SCALAR_KEYS = ("preferred_thresholds", "unknown_weight")


def _upgrades(base: Mapping[str, Any]):
    return (partial(upgrade_theme_pack_weights, base=base),)


WEIGHTS_FORMAT_VERSION = current_version(_upgrades({}))


def _is_weight(value: object) -> bool:
    return type(value) is int


def _as_theme_id(key: object) -> int | None:
    if type(key) is int:
        return key
    if isinstance(key, str) and key.isdigit():
        return int(key)
    return None


def normalize_theme_pack_weights(data: Mapping[str, Any], base: Mapping[str, Any]) -> dict[str, Any]:
    """把 data 里认得的值套到 base 上，返回完整的配置。

    base 必须是完整的配置；base 里没有的主题包 ID 和其他键都会被丢掉。
    """
    result = copy.deepcopy(dict(base))
    weights = result[WEIGHTS_KEY] = dict(base[WEIGHTS_KEY])

    for key in SCALAR_KEYS:
        if _is_weight(data.get(key)):
            result[key] = data[key]
    new_weights = data.get(WEIGHTS_KEY)
    if isinstance(new_weights, Mapping):
        for key, value in new_weights.items():
            theme_id = _as_theme_id(key)
            if theme_id in weights and _is_weight(value):
                weights[theme_id] = value
    return result


def read_theme_pack_weights(data: Mapping[str, Any], base: Mapping[str, Any]) -> dict[str, Any]:
    """读入外部数据（权重文件、导入内容，可能是旧格式），返回完整的配置。

    数据来自更新版本的 AALC 时抛 UnsupportedFormatError。
    """
    return normalize_theme_pack_weights(upgrade_to_current(data, _upgrades(base)), base)


def load_default_weights(path: str = THEME_PACK_LIST_EXAMPLE_PATH) -> dict[str, Any]:
    with open(path, encoding="utf-8") as file:
        loaded = YAML(typ="safe").load(file)
    return {
        **{key: loaded[key] for key in SCALAR_KEYS},
        WEIGHTS_KEY: {int(theme_id): weight for theme_id, weight in loaded[WEIGHTS_KEY].items()},
    }
