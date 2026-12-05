from __future__ import annotations

import pytest

from module.game_data.theme_pack_matching import identify_theme_pack, match_theme_pack
from module.game_data.theme_packs import load_theme_pack_names, theme_pack_candidates, theme_pack_ids_only_in

CARD_NOISE = ["LIMBUS", "COMPANY", "CAUTION", "IV"]


@pytest.mark.parametrize("language", ["en", "zh_cn"])
def test_every_selectable_pack_is_recognized_by_its_full_name(language: str) -> None:
    candidates = theme_pack_candidates(language)
    matched = {theme_id: match_theme_pack([*CARD_NOISE, name], candidates) for theme_id, name in candidates.items()}
    assert matched == {theme_id: theme_id for theme_id in candidates}


def test_extreme_only_packs_are_not_candidates() -> None:
    # AALC 跑不到 EXTREME 楼层；Line 1 卡面的 MADNESS 不能被认成 Line 1 : MADNESS
    extreme_only = set(range(1501, 1521))
    assert theme_pack_ids_only_in("extreme") == extreme_only
    for language in ("en", "zh_cn"):
        assert set(load_theme_pack_names()) - set(theme_pack_candidates(language)) == extreme_only


# | 分开卡面上的两行字
# fmt: off
CARD_TEXT = {
    "en": {
        "Miracle in District 20|BokGak": 1113, "Miracle in District 20": 1103,
        "Spring Cultivation|BokGak": 1121, "Spring Cultivation": 1121,
        # 实机上只读到标题一截
        "Nag": 1006, "Dev": 1310, "Deg": 1313, "shed": 1206, "ssed": 1301, "Tread": 1307, "Mne": 1128, "xte": 1407,
        "Unch": 1012, "Theb": 3001, "B·E": 3001,
        "": None, "Line": None,
    },
    "zh_cn": {
        # 普通和困难的同名系列
        "漫溢的暴食": 1311, "暴食重临": 1031, "20区的奇迹|复刻": 1113, "20区的奇迹": 1103,
        "切磋琢春|复刻": 1121, "切磋琢春": 1121,
        # 实机上只读到一截或读错字
        "海边": 1102, "凤皇": 3001, "切琢": 1121, "LCB定期体险": 1115,
        "号线": None,
    },
}
# fmt: on


@pytest.mark.parametrize("language", ["en", "zh_cn"])
def test_ocr_text_on_a_card_picks_one_pack_or_none(language: str) -> None:
    candidates = theme_pack_candidates(language)
    matched = {text: match_theme_pack([*CARD_NOISE, *text.split("|")], candidates) for text in CARD_TEXT[language]}
    assert matched == CARD_TEXT[language]


@pytest.mark.parametrize(
    ("ocr_lines", "language", "expected"),
    [
        (["20区的奇迹"], None, (1103, "zh_cn")),
        (["Miracle in District 20"], None, (1103, "en")),
        (["Miracle in District 20"], "en", (1103, "en")),
        (["Miracle in District 20"], "zh_cn", None),
        (CARD_NOISE, None, None),
    ],
)
def test_game_language_decides_which_names_are_tried(
    ocr_lines: list[str], language: str | None, expected: tuple[int, str] | None
) -> None:
    # 游戏语言还不知道时先试中文再试英文，认出来的语言用来同步 path_manager
    assert identify_theme_pack(ocr_lines, language) == expected
