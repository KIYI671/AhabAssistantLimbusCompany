from __future__ import annotations

from pathlib import Path

from module.game_data.theme_packs import THEME_PACK_COVERS, theme_pack_candidates, theme_pack_cover_path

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
