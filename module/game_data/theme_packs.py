from functools import cache
from typing import Literal

from ruamel.yaml import YAML

from module.game_data.names import LocalizedName

THEME_PACK_COVER_DIR = "./assets/app/theme_packs"
THEME_PACK_NAMES_PATH = "./assets/game_data/theme_pack_names.yaml"

OnlyIn = Literal["hard", "extreme"]


@cache
def _load_theme_pack_entries() -> dict[int, dict[str, str]]:
    with open(THEME_PACK_NAMES_PATH, encoding="utf-8") as file:
        return YAML(typ="safe").load(file)


def load_theme_pack_names() -> dict[int, LocalizedName]:
    return {
        theme_id: LocalizedName(en=entry["en"], zh=entry["zh"])
        for theme_id, entry in _load_theme_pack_entries().items()
    }


def theme_pack_ids_only_in(mode: OnlyIn) -> frozenset[int]:
    """只在该难度出现的主题包；数据由同步脚本按 wiki.gg 的楼层主题表生成"""
    return frozenset(theme_id for theme_id, entry in _load_theme_pack_entries().items() if entry.get("only_in") == mode)


def theme_pack_candidates(language: str) -> dict[int, str]:
    """AALC 跑不到 EXTREME 楼层，EXTREME 专用主题包不参与识别"""
    extreme_only = theme_pack_ids_only_in("extreme")
    return {
        theme_id: name.for_language(language)
        for theme_id, name in load_theme_pack_names().items()
        if theme_id not in extreme_only
    }


# 复刻包和号线共用封面；没收录封面的主题包显示 Unknown.png
THEME_PACK_COVERS: dict[int, str] = {
    1001: "The Forgotten.png",
    1002: "The Outcast.png",
    1003: "Flat-broke Gamblers.png",
    1004: "Automated Factory.png",
    1005: "The Unloving.png",
    1006: "Nagel and Hammer.png",
    1007: "Faith & Erosion.png",
    1008: "The Unconfronting.png",
    1009: "Nest, Workshop, and Technology.png",
    1010: "Falling Flowers.png",
    1011: "Tearful Things.png",
    1012: "The Unchanging.png",
    1013: "Lake World.png",
    1014: "Crawling Abyss.png",
    1015: "The Evil Defining.png",
    1016: "Dregs of the Manor.png",
    1017: "A Certain World.png",
    1018: "The Heartbreaking.png",
    1019: "La Manchaland Reopening.png",
    1020: "The Infinite Procession.png",
    1021: "The Dream Ending.png",
    1022: "Four Houses and Greed.png",
    1023: "The Surrendered Witnessing.png",
    1024: "Charm,Wander,Doubt.png",
    1025: "Textbook.png",
    1026: "Blade and Artwork.png",
    1027: "The Unsevering.png",
    1028: "Storefront Campout.png",
    1029: "An Anarchy of Colors.png",
    1030: "Creed of Preservation.png",
    1031: "Readvent of Gluttony.png",
    1101: "Hell's Chicken.png",
    1102: "ASEA.png",
    1103: "Miracle in District 20 BokGak.png",
    1104: "Vield My Flesh to Claim Their Bones BokGak.png",
    1105: "Timekilling Time BokGak.png",
    1106: "Marder on.the WARP Express BokGak.png",
    1107: "The Moon of Violet.png",
    1108: "Line 1.png",
    1109: "Line 1.png",
    1110: "Line 1.png",
    1111: "Line 1.png",
    1112: "Line 1.png",
    1113: "Miracle in District 20 BokGak.png",
    1114: "Full-Stopped by a Bullet.png",
    1115: "LCB Regular Checkup BokGak.png",
    1116: "Vield My Flesh to Claim Their Bones BokGak.png",
    1117: "Nocturnal Sweeping BokGak.png",
    1118: "Line 1.png",
    1119: "Hatred and Despair.png",
    1120: "Timekilling Time BokGak.png",
    1121: "Spring Cultivation BokGak.png",
    1122: "Pilgrimage of Compassion.png",
    1123: "Marder on.the WARP Express BokGak.png",
    1124: "The Dusk of Amber.png",
    1125: "LCB Regular Checkup BokGak.png",
    1126: "Twining Threads.png",
    1127: "Nocturnal Sweeping BokGak.png",
    1128: "Experience Memory.png",
    1201: "Slicers & Dicers.png",
    1202: "To be Cleaved.png",
    1203: "Piercers & Penetrators.png",
    1204: "To be Pierced.png",
    1205: "Crushers & Breakers.png",
    1206: "To be Crushed.png",
    1301: "Repressed Wrath.png",
    1302: "Unbound Wrath.png",
    1303: "Emotional Repression.png",
    1304: "Addicting Lust.png",
    1305: "Tangling Lust.png",
    1306: "Emotional Seduction.png",
    1307: "Treadwheel Sloth.png",
    1308: "Inert Sloth.png",
    1309: "Emotional Indolence.png",
    1310: "Devoured Gluttony.png",
    1311: "Excessive Gluttong.png",
    1312: "Emotional Craving.png",
    1313: "Degraded Gloom.png",
    1314: "Sunk Gloom.png",
    1315: "Emotional Flood.png",
    1316: "Vain Pride.png",
    1317: "Tyrannical Pride.png",
    1318: "Emotional Subservience.png",
    1319: "Insignificant Envy.png",
    1320: "Pitiful Envy.png",
    1321: "Emotional Judgment.png",
    1401: "Burning Haze.png",
    1402: "Season of the Flame.png",
    1403: "Trickled Sanguin Blood.png",
    1404: "Mountain of Corpses, Sea of Blood.png",
    1405: "Dizzying Waves.png",
    1406: "Abnormal Seismi Zone.png",
    1407: "Crushing External Force.png",
    1408: "Unrelenting Might.png",
    1409: "Sinking Pang.png",
    1410: "Sinking Deluge.png",
    1411: "Deep Sigh.png",
    1412: "Poised Breathing.png",
    1413: "Rising Power Supply.png",
    1414: "Thunder and Lightning.png",
    3001: "The BE.png",
}


def theme_pack_cover_path(theme_id: int) -> str:
    return f"{THEME_PACK_COVER_DIR}/{THEME_PACK_COVERS.get(theme_id, 'Unknown.png')}"
