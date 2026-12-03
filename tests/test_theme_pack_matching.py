from __future__ import annotations

import pytest

from module.game_data.theme_pack_matching import identify_theme_pack, match_theme_pack
from module.game_data.theme_packs import load_theme_pack_names, theme_pack_candidates

CARD_NOISE = ["LIMBUS", "COMPANY", "CAUTION", "IV"]


@pytest.mark.parametrize("language", ["en", "zh_cn"])
def test_every_selectable_pack_is_recognized_by_its_full_name(language: str) -> None:
    candidates = theme_pack_candidates(language)
    wrong = {
        theme_id: match_theme_pack([*CARD_NOISE, name], candidates)
        for theme_id, name in candidates.items()
        if match_theme_pack([*CARD_NOISE, name], candidates) != theme_id
    }
    assert wrong == {}


def test_extreme_only_packs_are_not_candidates() -> None:
    # AALC 跑不到 EXTREME 楼层；Line 1 卡面的 MADNESS 不能被认成 Line 1 : MADNESS
    names = load_theme_pack_names()
    assert set(names) - set(theme_pack_candidates("en")) == set(range(1501, 1521))


@pytest.mark.parametrize(
    ("ocr_lines", "theme_id"),
    [
        (["Miracle in District 20", "BokGak"], 1113),
        (["Miracle in District 20"], 1103),
        (["20区的奇迹", "复刻"], 1113),
        (["20区的奇迹"], 1103),
    ],
)
def test_reprint_is_told_apart_from_the_original_pack(ocr_lines: list[str], theme_id: int) -> None:
    language = "zh_cn" if any("一" <= char <= "鿿" for line in ocr_lines for char in line) else "en"
    assert match_theme_pack(ocr_lines, theme_pack_candidates(language)) == theme_id


@pytest.mark.parametrize(
    ("ocr_line", "theme_id"),
    [
        ("Nag", 1006),
        ("Dev", 1310),
        ("Deg", 1313),
        ("shed", 1206),
        ("ssed", 1301),
        ("Tread", 1307),
        ("Mne", 1128),
        ("xte", 1407),
        ("Unch", 1012),
        ("Theb", 3001),
        ("B·E", 3001),
    ],
)
def test_partial_english_titles_seen_in_game_are_recognized(ocr_line: str, theme_id: int) -> None:
    # 这些是旧版手写的 OCR 备用片段，都是实机上只读到标题一截的情况
    assert match_theme_pack([*CARD_NOISE, ocr_line], theme_pack_candidates("en")) == theme_id


@pytest.mark.parametrize(
    ("ocr_line", "theme_id"),
    [
        ("海边", 1102),
        ("凤皇", 3001),
        ("切琢", 1121),
        ("LCB定期体险", 1115),
    ],
)
def test_partial_or_misread_chinese_titles_seen_in_game_are_recognized(ocr_line: str, theme_id: int) -> None:
    assert match_theme_pack([*CARD_NOISE, ocr_line], theme_pack_candidates("zh_cn")) == theme_id


@pytest.mark.parametrize("ocr_lines", [CARD_NOISE, [], ["Line"], ["号线"]])
def test_text_that_fits_no_single_pack_is_unknown(ocr_lines: list[str]) -> None:
    language = "zh_cn" if "号线" in ocr_lines else "en"
    assert match_theme_pack(ocr_lines, theme_pack_candidates(language)) is None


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
