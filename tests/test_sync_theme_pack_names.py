import importlib.util
from pathlib import Path

import pytest

# scripts/ 不是包，site-packages 里还有同名 scripts 包会抢先被 import
_spec = importlib.util.spec_from_file_location(
    "sync_theme_pack_names", Path(__file__).parents[1] / "scripts" / "sync_theme_pack_names.py"
)
sync = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(sync)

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


def test_wiki_floor_table_is_mapped_to_game_ids_ignoring_punctuation_and_case() -> None:
    only_in = sync.parse_wiki_only_in(WIKITEXT)
    en_names = {1001: "The Forgotten", 1012: "sun-shower", 1501: "Pinned!"}

    assert only_in == {"Sunshower": "hard", "Pinned": "extreme"}
    assert sync.match_wiki_names(only_in, en_names) == {1012: "hard", 1501: "extreme"}


def test_wiki_name_missing_from_game_data_stops_the_sync() -> None:
    with pytest.raises(ValueError, match="Unknown Pack"):
        sync.match_wiki_names({"Unknown Pack": "hard"}, {1001: "The Forgotten"})
