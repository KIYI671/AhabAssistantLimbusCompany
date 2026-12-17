import re
import unicodedata
from collections.abc import Mapping, Sequence
from difflib import SequenceMatcher

from module.game_data.theme_packs import theme_pack_candidates

# 一截文字至少这么长才拿来认包，太短的片段会同时出现在很多包名里
MIN_FRAGMENT_LENGTH = 3
MIN_CJK_FRAGMENT_LENGTH = 2
MIN_SIMILARITY = 0.8
GAME_LANGUAGES = ("zh_cn", "en")

# 通用规则认不出、实机上见过的读法：归一化后的整行 → 游戏 ID
OCR_READINGS: dict[str, int] = {
    "be": 3001,  # The B.E. 卡面读成 B·E
    "切琢": 1121,  # 切磋琢春
}


def normalize(text: str) -> str:
    return "".join(char for char in unicodedata.normalize("NFKC", text).lower() if char.isalnum())


def _is_long_enough(fragment: str) -> bool:
    minimum = MIN_CJK_FRAGMENT_LENGTH if re.search(r"[一-鿿]", fragment) else MIN_FRAGMENT_LENGTH
    return len(fragment) >= minimum


def _best_window_similarity(name: str, text: str) -> float:
    return max(
        SequenceMatcher(None, name, text[start : start + len(name)]).ratio()
        for start in range(max(len(text) - len(name), 0) + 1)
    )


def match_theme_pack(ocr_lines: Sequence[str], candidates: Mapping[int, str]) -> int | None:
    names = {theme_id: normalize(name) for theme_id, name in candidates.items()}
    lines = [line for line in map(normalize, ocr_lines) if line]
    text = "".join(lines)

    whole = [theme_id for theme_id, name in names.items() if name and name in text]
    if whole:
        return max(whole, key=lambda theme_id: len(names[theme_id]))

    for line in lines:
        if line in OCR_READINGS and OCR_READINGS[line] in names:
            return OCR_READINGS[line]
        if not _is_long_enough(line):
            continue
        containing = [theme_id for theme_id, name in names.items() if line in name]
        if len(containing) == 1:
            return containing[0]

    scores = sorted(((_best_window_similarity(name, text), theme_id) for theme_id, name in names.items()), reverse=True)
    (best_score, best_id), (runner_up_score, _) = (*scores, (0.0, None), (0.0, None))[:2]
    if best_score >= MIN_SIMILARITY and best_score > runner_up_score:
        return best_id
    return None


def identify_theme_pack(ocr_lines: Sequence[str], language: str | None) -> tuple[int, str] | None:
    """按游戏语言认卡包，返回 (主题包 ID, 认出时用的语言)；语言未知时先试中文再试英文。"""
    languages = (language,) if language in GAME_LANGUAGES else GAME_LANGUAGES
    for candidate_language in languages:
        theme_id = match_theme_pack(ocr_lines, theme_pack_candidates(candidate_language))
        if theme_id is not None:
            return theme_id, candidate_language
    return None
