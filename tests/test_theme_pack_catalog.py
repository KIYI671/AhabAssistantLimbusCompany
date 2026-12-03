"""
theme pack catalog test

主题包权重的唯一来源是 assets/config/theme_pack_list.example.yaml
module/game_data/theme_packs.py 以主题包为单位登记游戏 ID、中英关键词、OCR 备用片段和封面，
游戏内的中英文全名见 assets/game_data/theme_pack_names.yaml

主题包选择走 Automation.find_str_in_text 的子串匹配（忽略空格），
因此 key 是卡包名的片段而不是全名。find_str_in_text 按 dict 的插入顺序
遍历，先匹配上的先返回，所以 yaml 里的书写顺序决定了片段的归属，
这里按同样的顺序校验
"""

from __future__ import annotations

import copy
from pathlib import Path
from typing import Dict, List, Optional

import pytest
from ruamel.yaml import YAML

from module.game_data.theme_packs import (
    THEME_PACK_BY_KEYWORD,
    THEME_PACKS,
    load_theme_pack_names,
    set_theme_pack_weight,
)

REPO_ROOT: Path = Path(__file__).resolve().parents[1]
CATALOG_PATH: Path = REPO_ROOT / "assets" / "config" / "theme_pack_list.example.yaml"
COVER_DIR: Path = REPO_ROOT / "assets" / "app" / "theme_packs"


def _catalog() -> Dict[str, Dict[str, int]]:
    """从 example.yaml 里加载各难度的主题包权重表"""
    data = YAML().load(CATALOG_PATH.read_text(encoding="utf-8"))
    assert isinstance(data, dict), f"theme_pack_list.example.yaml 顶层应为 mapping，实际为 {type(data).__name__}"
    return {
        section: {str(key): int(weight) for key, weight in data[section].items()}
        for section in (
            "theme_pack_list",
            "theme_pack_list_hard",
            "theme_pack_list_cn",
            "theme_pack_list_hard_cn",
        )
    }


def _keywords(*sections: str) -> List[str]:
    """按 get_effective_theme_pack_list 合并名单的顺序取出关键词"""
    catalog = _catalog()
    return [key for section in sections for key in catalog[section]]


def _match(text: str, keywords: List[str]) -> Optional[str]:
    """复刻 Automation.find_str_in_text：忽略空格的子串匹配，按顺序取首个命中"""
    haystack = text.replace(" ", "").lower()
    for keyword in keywords:
        if keyword.replace(" ", "").lower() in haystack:
            return keyword
    return None


def test_user_config_merge_drops_keywords_removed_from_the_example() -> None:
    # 关键词改名后，用户配置里的旧关键词必须丢弃：残留的短关键词仍会参与
    # OCR 子串匹配，并抢走困难侧同名系列卡包（如 und 抢 Unbound Wrath）
    from module.config.config import Theme_pack_list

    merged = {
        "preferred_thresholds": 0,
        "theme_pack_list": {"nagel": 0, "devoured": 0},
        "theme_pack_list_hard": {"excessive": -5},
    }
    user_config = {
        "preferred_thresholds": 2,
        "theme_pack_list": {"nagel": 1, "und": 0, "glutton": 0},
        "theme_pack_list_hard": {"excessive": -5},
    }
    Theme_pack_list._update_config(merged, user_config)

    assert merged["preferred_thresholds"] == 2
    assert merged["theme_pack_list"] == {"nagel": 1, "devoured": 0}
    assert merged["theme_pack_list_hard"] == {"excessive": -5}


def test_example_yaml_lists_exactly_the_catalog_keywords() -> None:
    # 主关键词和 OCR 备用片段在 yaml 里都要有独立权重，yaml 里也不能有目录外的 key
    catalog = _catalog()
    for section, weights in catalog.items():
        keywords = [
            keyword for pack in THEME_PACKS for name, keys in pack.weight_keys() if name == section for keyword in keys
        ]
        assert len(keywords) == len(set(keywords)), f"{section} 有关键词属于多个主题包"
        assert set(weights) == set(keywords), section


def test_every_keyword_of_a_pack_shares_one_default_weight() -> None:
    # 同一主题包的中英关键词与备用片段权重必须一致，否则选包行为会随界面语言或 OCR 结果变化
    catalog = _catalog()
    for pack in THEME_PACKS:
        weights = {catalog[section][key] for section, keys in pack.weight_keys() for key in keys}
        assert len(weights) == 1, f"{pack.keyword_en} 的默认权重不一致：{weights}"


@pytest.mark.parametrize(
    ("edited_keyword", "synced"),
    [
        (
            "未曾面对",
            {"theme_pack_list": ["unconf"], "theme_pack_list_cn": ["无作为", "未曾面对"]},
        ),
        (
            "Theb",
            {"theme_pack_list_hard": ["Theb", "b·e"], "theme_pack_list_hard_cn": ["凤·皇", "凤皇"]},
        ),
    ],
)
def test_editing_one_keyword_updates_the_whole_theme_pack(edited_keyword: str, synced: Dict[str, List[str]]) -> None:
    # 权重弹窗只展示当前语言的主关键词，改一个卡片要同步另一种语言和所有 OCR 备用片段
    weights = YAML().load(CATALOG_PATH.read_text(encoding="utf-8"))
    expected = copy.deepcopy(weights)
    for section, keys in synced.items():
        for key in keys:
            expected[section][key] = 7

    set_theme_pack_weight(weights, THEME_PACK_BY_KEYWORD[edited_keyword], 7)

    assert weights == expected


def test_every_game_theme_pack_resolves_to_the_entry_that_declares_it() -> None:
    # 普通名单先于困难名单合并，困难模式按合并后的顺序匹配；
    # 游戏或零协会改名、新增卡包抢走片段时，这里会指出是哪个 ID 认错了
    names = load_theme_pack_names()
    en_keywords = _keywords("theme_pack_list", "theme_pack_list_hard")
    zh_keywords = _keywords("theme_pack_list_cn", "theme_pack_list_hard_cn")
    mismatches = []
    for pack in THEME_PACKS:
        for theme_id in pack.theme_ids:
            name = names[theme_id]
            for text, keywords in ((name.en, en_keywords), (name.zh, zh_keywords)):
                matched = _match(text, keywords)
                if THEME_PACK_BY_KEYWORD.get(matched) is not pack:
                    mismatches.append((theme_id, text, matched, pack.keyword_en))
    assert mismatches == []


def test_every_theme_pack_except_the_unknown_fallback_declares_game_ids() -> None:
    declared = [theme_id for pack in THEME_PACKS for theme_id in pack.theme_ids]
    assert len(declared) == len(set(declared)), "同一个游戏 ID 登记在了多个主题包下"
    assert [pack.keyword_en for pack in THEME_PACKS if not pack.theme_ids] == ["unknown"]


def test_renamed_translations_keep_old_and_new_keywords() -> None:
    # 零协会把「无作为者」改为「未曾面对」、「无慈悲者」改为「无法去爱」
    # 新旧译名没有公共子串，两边都要能命中且权重一致
    base_cn = _catalog()["theme_pack_list_cn"]
    for old_name, new_name in (("无作为", "未曾面对"), ("无慈悲", "无法去爱")):
        assert new_name in base_cn, f"缺少新译名关键词 {new_name}"
        assert base_cn[new_name] == base_cn[old_name], f"{new_name} 与 {old_name} 权重不一致"

    keywords = _keywords("theme_pack_list_cn")
    assert _match("无作为者", keywords) == "无作为"
    assert _match("未曾面对", keywords) == "未曾面对"
    assert _match("无慈悲者", keywords) == "无慈悲"
    assert _match("无法去爱", keywords) == "无法去爱"


def test_unknown_fallback_weight_is_configurable() -> None:
    # 识别不到任何关键词时兜底到「未知 / unknown」的权重，而不是硬编码常量
    catalog = _catalog()
    assert "unknown" in catalog["theme_pack_list"], "英文名单缺少 unknown 兜底项"
    assert "未知" in catalog["theme_pack_list_cn"], "中文名单缺少未知兜底项"
    assert catalog["theme_pack_list"]["unknown"] == catalog["theme_pack_list_cn"]["未知"]

    source = (REPO_ROOT / "tasks" / "mirror" / "select_theme_pack.py").read_text(encoding="utf-8")
    assert 'theme_pack_list_zh.get("未知"' in source, "兜底权重未从中文名单读取"
    assert 'theme_pack_list_en.get("unknown"' in source, "兜底权重未从英文名单读取"
    assert "theme_pack_weight = unknown_weight" in source, "未命中分支未使用兜底权重"


def test_configured_covers_exist() -> None:
    # 展示名和封面都以权重 key 为准，配置了封面就必须有对应图片
    missing = sorted(pack.cover for pack in THEME_PACKS if not (COVER_DIR / pack.cover).is_file())
    assert missing == [], f"配置了不存在的封面：{missing}"
