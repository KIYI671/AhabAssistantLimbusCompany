import importlib.util
from pathlib import Path

import pytest

# scripts/ 不是包，site-packages 里还有同名 scripts 包会抢先被 import
_spec = importlib.util.spec_from_file_location(
    "sync_theme_pack_names", Path(__file__).parents[1] / "scripts" / "sync_theme_pack_names.py"
)
sync = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sync)
match_wiki_names = sync.match_wiki_names
parse_wiki_only_in = sync.parse_wiki_only_in

WIKITEXT = """<h4>Canto Themes</h4>
{| class="wikitable"
! Theme Pack !! Normal !! Hard
|-
| [[The Forgotten Theme Pack|link=x]]
| 1F-2F
| 1F-5F
|-
| [[Sunshower Theme Pack|link=x]]
| -
| 3F-5F
|}
<h4>EXTREME Exclusive Themes</h4>
{| class="wikitable"
|-
| [[Pinned Theme Pack|link=x]]
| -
| -
|}
"""


def test_wiki_rows_say_which_packs_only_appear_in_harder_modes() -> None:
    assert parse_wiki_only_in(WIKITEXT) == {"Sunshower": "hard", "Pinned": "extreme"}


def test_wiki_names_map_to_game_ids_ignoring_punctuation_and_case() -> None:
    en_names = {1001: "The Forgotten", 1012: "Sunshower", 1501: "Pinned!"}
    assert match_wiki_names({"Sunshower": "hard", "pinned": "extreme"}, en_names) == {1012: "hard", 1501: "extreme"}


def test_wiki_name_missing_from_game_data_stops_the_sync() -> None:
    with pytest.raises(ValueError, match="Unknown Pack"):
        match_wiki_names({"Unknown Pack": "hard"}, {1001: "The Forgotten"})
