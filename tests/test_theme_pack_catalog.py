from __future__ import annotations

from pathlib import Path

import pytest

from module.game_data.theme_packs import (
    THEME_PACK_COVERS,
    theme_pack_candidates,
    theme_pack_cover_path,
    theme_pack_ids_only_in,
)

# 封面图很大，没有复制进测试的临时目录，按仓库根目录找
REPO_ROOT = Path(__file__).resolve().parents[1]


def test_configured_covers_exist() -> None:
    missing = {
        theme_id: path
        for theme_id in THEME_PACK_COVERS
        if not (REPO_ROOT / (path := theme_pack_cover_path(theme_id))).exists()
    }
    assert missing == {}


def test_covers_only_name_selectable_packs() -> None:
    assert set(THEME_PACK_COVERS) <= set(theme_pack_candidates("en"))


def test_pack_without_cover_shows_the_unknown_cover() -> None:
    assert Path(theme_pack_cover_path(1129)).name == "Unknown.png"


@pytest.mark.parametrize(
    ("theme_id", "hard_only"),
    [(1108, True), (1113, True), (1103, False), (3001, True), (1001, False), (1129, False)],
)
def test_hard_only_packs_follow_the_wiki_floor_table(theme_id: int, hard_only: bool) -> None:
    # 1113 是 20 区的奇迹复刻（BokGak），原版 1103 普通模式也会出；1129 普通模式 5F 出现
    assert (theme_id in theme_pack_ids_only_in("hard")) is hard_only


def test_hard_only_packs_are_selectable_candidates() -> None:
    assert theme_pack_ids_only_in("hard") <= set(theme_pack_candidates("en"))


def test_extreme_only_packs_are_never_candidates() -> None:
    extreme_only = theme_pack_ids_only_in("extreme")
    assert 1501 in extreme_only
    assert not extreme_only & set(theme_pack_candidates("zh_cn"))
