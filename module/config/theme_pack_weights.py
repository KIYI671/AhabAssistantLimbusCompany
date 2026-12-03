"""主题包权重配置：按游戏主题包 ID 存权重，并把旧版按 OCR 关键词分四段的配置迁移过来。"""

from __future__ import annotations

import copy
from collections.abc import Iterable, Mapping
from typing import Any

from ruamel.yaml import YAML

from module import THEME_PACK_LIST_EXAMPLE_PATH

WEIGHTS_KEY = "theme_pack_weights"
SCALAR_KEYS = ("preferred_thresholds", "unknown_weight")
LEGACY_UNKNOWN_KEYS = ("unknown", "未知")
# 中文段在前：迁移时同一个主题包取第一个改过的值
LEGACY_SECTIONS = ("theme_pack_list_cn", "theme_pack_list_hard_cn", "theme_pack_list", "theme_pack_list_hard")

# 旧版关键词到主题包 ID 的对照，冻结自旧目录（含 OCR 备用片段）；"暴食" 是上游 main 用的旧关键词
LEGACY_KEYWORD_THEME_IDS: dict[str, tuple[int, ...]] = {
    "forgot": (1001,),
    "遗忘": (1001,),
    "gambl": (1003,),
    "赌徒": (1003,),
    "nagel": (1006,),
    "nag": (1006,),
    "钉与锤": (1006,),
    "faith": (1007,),
    "信仰": (1007,),
    "unconf": (1008,),
    "无作为": (1008,),
    "未曾面对": (1008,),
    "workshop": (1009,),
    "工坊": (1009,),
    "tearful": (1011,),
    "落泪": (1011,),
    "lake": (1013,),
    "湖的": (1013,),
    "dregs": (1016,),
    "宅邸": (1016,),
    "certain": (1017,),
    "某个世界": (1017,),
    "chick": (1101,),
    "地狱鸡": (1101,),
    "s.e.a": (1102,),
    "海·边": (1102,),
    "海边": (1102,),
    "miracle": (1103, 1113),
    "区的奇": (1103, 1113),
    "bullet": (1114,),
    "句点": (1114,),
    "cleaved": (1202,),
    "当斩": (1202,),
    "penetra": (1203,),
    "穿刺者": (1203,),
    "pierced": (1204,),
    "当贯": (1204,),
    "crushers": (1205,),
    "粉碎者": (1205,),
    "repression": (1303,),
    "情感压迫": (1303,),
    "addict": (1304,),
    "沉迷的": (1304,),
    "seduct": (1306,),
    "情感困惑": (1306,),
    "dolen": (1309,),
    "情感懒": (1309,),
    "devoured": (1310,),
    "dev": (1310,),
    "吞噬的": (1310,),
    "cravi": (1312,),
    "情感饥渴": (1312,),
    "degraded": (1313,),
    "deg": (1313,),
    "落的忧": (1313,),
    "subserv": (1318,),
    "情感屈从": (1318,),
    "nsignif": (1319,),
    "寒微": (1319,),
    "judgment": (1321,),
    "情感评判": (1321,),
    "outcast": (1002,),
    "无归属": (1002,),
    "crushed": (1206,),
    "shed": (1206,),
    "当碎": (1206,),
    "automated": (1004,),
    "自动": (1004,),
    "spring": (1121,),
    "琢春": (1121,),
    "切琢": (1121,),
    "unloving": (1005,),
    "无慈悲": (1005,),
    "无法去爱": (1005,),
    "flowers": (1010,),
    "落花": (1010,),
    "abyss": (1014,),
    "伏行": (1014,),
    "bones": (1104, 1116),
    "骨断": (1104, 1116),
    "time": (1105, 1120),
    "时间杀人": (1105, 1120),
    "warp": (1106, 1123),
    "谋杀": (1106, 1123),
    "violet": (1107,),
    "紫罗兰": (1107,),
    "dicers": (1201,),
    "斩切": (1201,),
    "repressed": (1301,),
    "ssed": (1301,),
    "压抑的": (1301,),
    "treadwheel": (1307,),
    "tread": (1307,),
    "空转": (1307,),
    "flood": (1315,),
    "沉溺者": (1315,),
    "vain": (1316,),
    "虚张声势": (1316,),
    "check": (1115, 1125),
    "体检": (1115, 1125),
    "体险": (1115, 1125),
    "sweep": (1117, 1127),
    "清扫": (1117, 1127),
    "Hatred": (1119,),
    "绝望": (1119,),
    "Wander": (1024,),
    "彷徨": (1024,),
    "dusk": (1124,),
    "黄昏": (1124,),
    "thread": (1126,),
    "绞丝": (1126,),
    "compassion": (1122,),
    "巡礼": (1122,),
    "mnestic": (1128,),
    "mne": (1128,),
    "经验": (1128,),
    "campout": (1028,),
    "开店": (1028,),
    "seismic": (1406,),
    "地震": (1406,),
    "external": (1407,),
    "xte": (1407,),
    "破坏性": (1407,),
    "thunder": (1414,),
    "电闪雷鸣": (1414,),
    "sanguine": (1403,),
    "渗出的": (1403,),
    "dizzying": (1405,),
    "缭乱的": (1405,),
    "pang": (1409,),
    "沉于": (1409,),
    "sigh": (1411,),
    "叹息": (1411,),
    "supply": (1413,),
    "动力": (1413,),
    "four": (1022,),
    "家族": (1022,),
    "opening": (1019,),
    "开园": (1019,),
    "procession": (1020,),
    "无尽的": (1020,),
    "unchanging": (1012,),
    "unch": (1012,),
    "无改变": (1012,),
    "evil": (1015,),
    "定义为": (1015,),
    "heartb": (1018,),
    "心意相": (1018,),
    "line": (1108, 1109, 1110, 1111, 1112, 1118),
    "号线": (1108, 1109, 1110, 1111, 1112, 1118),
    "unbound": (1302,),
    "解放的": (1302,),
    "tangling": (1305,),
    "束缚的": (1305,),
    "inert": (1308,),
    "停滞的": (1308,),
    "excessive": (1311,),
    "漫溢的": (1311,),
    "sunk": (1314,),
    "沉溺的": (1314,),
    "pride": (1317,),
    "自以为": (1317,),
    "pitiful": (1320,),
    "凄惨的": (1320,),
    "haze": (1401,),
    "摇曳": (1401,),
    "season": (1402,),
    "盛火": (1402,),
    "corpses": (1404,),
    "血海": (1404,),
    "might": (1408,),
    "破竹": (1408,),
    "deluge": (1410,),
    "沉沦泛": (1410,),
    "poised": (1412,),
    "循环呼": (1412,),
    "ending": (1021,),
    "终焉": (1021,),
    "witnessing": (1023,),
    "观望": (1023,),
    "Text": (1025,),
    "教材": (1025,),
    "Blade": (1026,),
    "刀与作": (1026,),
    "Unsever": (1027,),
    "割舍": (1027,),
    "Theb": (3001,),
    "b·e": (3001,),
    "凤·皇": (3001,),
    "凤皇": (3001,),
    "anarchy": (1029,),
    "纷繁": (1029,),
    "creed": (1030,),
    "保存的": (1030,),
    "readvent": (1031,),
    "重临": (1031,),
    "暴食": (1031,),
}


def _is_weight(value: object) -> bool:
    return type(value) is int


def _as_theme_id(key: object) -> int | None:
    if type(key) is int:
        return key
    if isinstance(key, str) and key.isdigit():
        return int(key)
    return None


def _first_changed(values: Iterable[int], current: int) -> int:
    return next((value for value in values if value != current), current)


def _legacy_values(data: Mapping[str, Any]) -> tuple[dict[int, list[int]], list[int]]:
    by_id: dict[int, list[int]] = {}
    unknown: list[int] = []
    for section_name in LEGACY_SECTIONS:
        section = data.get(section_name)
        if not isinstance(section, Mapping):
            continue
        for keyword, value in section.items():
            if not _is_weight(value):
                continue
            if keyword in LEGACY_UNKNOWN_KEYS:
                unknown.append(value)
            for theme_id in LEGACY_KEYWORD_THEME_IDS.get(keyword, ()):
                by_id.setdefault(theme_id, []).append(value)
    return by_id, unknown


def normalize_theme_pack_weights(data: Mapping[str, Any], base: Mapping[str, Any]) -> dict[str, Any]:
    """把 data（新格式、旧格式或两者混合）里认得的值套到 base 上，返回完整的新格式配置。

    base 必须是完整的新格式配置；base 里没有的主题包 ID 和其他键都会被丢掉。
    """
    result = copy.deepcopy(dict(base))
    weights = result[WEIGHTS_KEY] = dict(base[WEIGHTS_KEY])

    legacy_by_id, legacy_unknown = _legacy_values(data)
    for theme_id, values in legacy_by_id.items():
        if theme_id in weights:
            weights[theme_id] = _first_changed(values, weights[theme_id])
    result["unknown_weight"] = _first_changed(legacy_unknown, result["unknown_weight"])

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


def load_default_weights(path: str = THEME_PACK_LIST_EXAMPLE_PATH) -> dict[str, Any]:
    with open(path, encoding="utf-8") as file:
        loaded = YAML(typ="safe").load(file)
    return {
        **{key: loaded[key] for key in SCALAR_KEYS},
        WEIGHTS_KEY: {int(theme_id): weight for theme_id, weight in loaded[WEIGHTS_KEY].items()},
    }
