from collections.abc import MutableMapping
from dataclasses import dataclass

from ruamel.yaml import YAML

from module.game_data.names import LocalizedName

THEME_PACK_COVER_DIR = "./assets/app/theme_packs"
THEME_PACK_NAMES_PATH = "./assets/game_data/theme_pack_names.yaml"


def load_theme_pack_names() -> dict[int, LocalizedName]:
    with open(THEME_PACK_NAMES_PATH, encoding="utf-8") as file:
        data = YAML(typ="safe").load(file)
    return {theme_id: LocalizedName(**name) for theme_id, name in data.items()}


# EXTREME 专用主题包，AALC 跑不到 EXTREME 楼层
EXTREME_ONLY_THEME_IDS = range(1501, 1521)


def theme_pack_candidates(language: str) -> dict[int, str]:
    return {
        theme_id: name.for_language(language)
        for theme_id, name in load_theme_pack_names().items()
        if theme_id not in EXTREME_ONLY_THEME_IDS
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


@dataclass(frozen=True, kw_only=True)
class ThemePack:
    keyword_en: str
    keyword_zh: str
    cover: str
    # 游戏内主题包 ID，见 theme_pack_names.yaml；一个条目可以覆盖复刻、号线这类同名系列
    theme_ids: tuple[int, ...] = ()
    hard: bool = False
    # 备用片段在 yaml 里有独立权重、跟随主关键词同步，但不在权重弹窗里单独展示
    ocr_aliases_en: tuple[str, ...] = ()
    ocr_aliases_zh: tuple[str, ...] = ()

    @property
    def cover_path(self) -> str:
        return f"{THEME_PACK_COVER_DIR}/{self.cover}"

    def weight_keys(self) -> tuple[tuple[str, tuple[str, ...]], tuple[str, tuple[str, ...]]]:
        section = "theme_pack_list_hard" if self.hard else "theme_pack_list"
        return (
            (section, (self.keyword_en, *self.ocr_aliases_en)),
            (f"{section}_cn", (self.keyword_zh, *self.ocr_aliases_zh)),
        )


# 关键词是游戏内卡包名的片段，对应 theme_pack_list*.yaml 的 key；匹配顺序由 yaml 决定，不由这里决定
THEME_PACKS: tuple[ThemePack, ...] = (
    ThemePack(theme_ids=(1001,), keyword_en="forgot", keyword_zh="遗忘", cover="The Forgotten.png"),
    ThemePack(theme_ids=(1003,), keyword_en="gambl", keyword_zh="赌徒", cover="Flat-broke Gamblers.png"),
    ThemePack(
        theme_ids=(1006,),
        keyword_en="nagel",
        keyword_zh="钉与锤",
        cover="Nagel and Hammer.png",
        ocr_aliases_en=("nag",),
    ),
    ThemePack(theme_ids=(1007,), keyword_en="faith", keyword_zh="信仰", cover="Faith & Erosion.png"),
    ThemePack(
        theme_ids=(1008,),
        keyword_en="unconf",
        keyword_zh="无作为",
        cover="The Unconfronting.png",
        ocr_aliases_zh=("未曾面对",),
    ),
    ThemePack(theme_ids=(1009,), keyword_en="workshop", keyword_zh="工坊", cover="Nest, Workshop, and Technology.png"),
    ThemePack(theme_ids=(1011,), keyword_en="tearful", keyword_zh="落泪", cover="Tearful Things.png"),
    ThemePack(theme_ids=(1013,), keyword_en="lake", keyword_zh="湖的", cover="Lake World.png"),
    ThemePack(theme_ids=(1016,), keyword_en="dregs", keyword_zh="宅邸", cover="Dregs of the Manor.png"),
    ThemePack(theme_ids=(1017,), keyword_en="certain", keyword_zh="某个世界", cover="A Certain World.png"),
    ThemePack(theme_ids=(1101,), keyword_en="chick", keyword_zh="地狱鸡", cover="Hell's Chicken.png"),
    ThemePack(theme_ids=(1102,), keyword_en="s.e.a", keyword_zh="海·边", cover="ASEA.png", ocr_aliases_zh=("海边",)),
    ThemePack(
        theme_ids=(1103, 1113), keyword_en="miracle", keyword_zh="区的奇", cover="Miracle in District 20 BokGak.png"
    ),
    ThemePack(theme_ids=(1114,), keyword_en="bullet", keyword_zh="句点", cover="Full-Stopped by a Bullet.png"),
    ThemePack(theme_ids=(1202,), keyword_en="cleaved", keyword_zh="当斩", cover="To be Cleaved.png"),
    ThemePack(theme_ids=(1203,), keyword_en="penetra", keyword_zh="穿刺者", cover="Piercers & Penetrators.png"),
    ThemePack(theme_ids=(1204,), keyword_en="pierced", keyword_zh="当贯", cover="To be Pierced.png"),
    ThemePack(theme_ids=(1205,), keyword_en="crushers", keyword_zh="粉碎者", cover="Crushers & Breakers.png"),
    ThemePack(theme_ids=(1303,), keyword_en="repression", keyword_zh="情感压迫", cover="Emotional Repression.png"),
    ThemePack(theme_ids=(1304,), keyword_en="addict", keyword_zh="沉迷的", cover="Addicting Lust.png"),
    ThemePack(theme_ids=(1306,), keyword_en="seduct", keyword_zh="情感困惑", cover="Emotional Seduction.png"),
    ThemePack(theme_ids=(1309,), keyword_en="dolen", keyword_zh="情感懒", cover="Emotional Indolence.png"),
    ThemePack(
        theme_ids=(1310,),
        keyword_en="devoured",
        keyword_zh="吞噬的",
        cover="Devoured Gluttony.png",
        ocr_aliases_en=("dev",),
    ),
    ThemePack(theme_ids=(1312,), keyword_en="cravi", keyword_zh="情感饥渴", cover="Emotional Craving.png"),
    ThemePack(
        theme_ids=(1313,),
        keyword_en="degraded",
        keyword_zh="落的忧",
        cover="Degraded Gloom.png",
        ocr_aliases_en=("deg",),
    ),
    ThemePack(theme_ids=(1318,), keyword_en="subserv", keyword_zh="情感屈从", cover="Emotional Subservience.png"),
    ThemePack(theme_ids=(1319,), keyword_en="nsignif", keyword_zh="寒微", cover="Insignificant Envy.png"),
    ThemePack(theme_ids=(1321,), keyword_en="judgment", keyword_zh="情感评判", cover="Emotional Judgment.png"),
    ThemePack(theme_ids=(1002,), keyword_en="outcast", keyword_zh="无归属", cover="The Outcast.png"),
    ThemePack(
        theme_ids=(1206,), keyword_en="crushed", keyword_zh="当碎", cover="To be Crushed.png", ocr_aliases_en=("shed",)
    ),
    ThemePack(theme_ids=(1004,), keyword_en="automated", keyword_zh="自动", cover="Automated Factory.png"),
    ThemePack(
        theme_ids=(1121,),
        keyword_en="spring",
        keyword_zh="琢春",
        cover="Spring Cultivation BokGak.png",
        ocr_aliases_zh=("切琢",),
    ),
    ThemePack(
        theme_ids=(1005,),
        keyword_en="unloving",
        keyword_zh="无慈悲",
        cover="The Unloving.png",
        ocr_aliases_zh=("无法去爱",),
    ),
    ThemePack(theme_ids=(1010,), keyword_en="flowers", keyword_zh="落花", cover="Falling Flowers.png"),
    ThemePack(theme_ids=(1014,), keyword_en="abyss", keyword_zh="伏行", cover="Crawling Abyss.png"),
    ThemePack(
        theme_ids=(1104, 1116),
        keyword_en="bones",
        keyword_zh="骨断",
        cover="Vield My Flesh to Claim Their Bones BokGak.png",
    ),
    ThemePack(theme_ids=(1105, 1120), keyword_en="time", keyword_zh="时间杀人", cover="Timekilling Time BokGak.png"),
    ThemePack(
        theme_ids=(1106, 1123), keyword_en="warp", keyword_zh="谋杀", cover="Marder on.the WARP Express BokGak.png"
    ),
    ThemePack(theme_ids=(1107,), keyword_en="violet", keyword_zh="紫罗兰", cover="The Moon of Violet.png"),
    ThemePack(theme_ids=(1201,), keyword_en="dicers", keyword_zh="斩切", cover="Slicers & Dicers.png"),
    ThemePack(
        theme_ids=(1301,),
        keyword_en="repressed",
        keyword_zh="压抑的",
        cover="Repressed Wrath.png",
        ocr_aliases_en=("ssed",),
    ),
    ThemePack(
        theme_ids=(1307,),
        keyword_en="treadwheel",
        keyword_zh="空转",
        cover="Treadwheel Sloth.png",
        ocr_aliases_en=("tread",),
    ),
    ThemePack(theme_ids=(1315,), keyword_en="flood", keyword_zh="沉溺者", cover="Emotional Flood.png"),
    ThemePack(theme_ids=(1316,), keyword_en="vain", keyword_zh="虚张声势", cover="Vain Pride.png"),
    ThemePack(
        theme_ids=(1115, 1125),
        keyword_en="check",
        keyword_zh="体检",
        cover="LCB Regular Checkup BokGak.png",
        ocr_aliases_zh=("体险",),
    ),
    ThemePack(theme_ids=(1117, 1127), keyword_en="sweep", keyword_zh="清扫", cover="Nocturnal Sweeping BokGak.png"),
    ThemePack(theme_ids=(1119,), keyword_en="Hatred", keyword_zh="绝望", cover="Hatred and Despair.png"),
    ThemePack(theme_ids=(1024,), keyword_en="Wander", keyword_zh="彷徨", cover="Charm,Wander,Doubt.png"),
    ThemePack(theme_ids=(1124,), keyword_en="dusk", keyword_zh="黄昏", cover="The Dusk of Amber.png"),
    ThemePack(theme_ids=(1126,), keyword_en="thread", keyword_zh="绞丝", cover="Twining Threads.png"),
    ThemePack(theme_ids=(1122,), keyword_en="compassion", keyword_zh="巡礼", cover="Pilgrimage of Compassion.png"),
    ThemePack(
        theme_ids=(1128,),
        keyword_en="mnestic",
        keyword_zh="经验",
        cover="Experience Memory.png",
        ocr_aliases_en=("mne",),
    ),
    ThemePack(theme_ids=(1028,), keyword_en="campout", keyword_zh="开店", cover="Storefront Campout.png"),
    ThemePack(keyword_en="unknown", keyword_zh="未知", cover="Unknown.png"),
    ThemePack(theme_ids=(1406,), keyword_en="seismic", keyword_zh="地震", cover="Abnormal Seismi Zone.png", hard=True),
    ThemePack(
        theme_ids=(1407,),
        keyword_en="external",
        keyword_zh="破坏性",
        cover="Crushing External Force.png",
        hard=True,
        ocr_aliases_en=("xte",),
    ),
    ThemePack(
        theme_ids=(1414,), keyword_en="thunder", keyword_zh="电闪雷鸣", cover="Thunder and Lightning.png", hard=True
    ),
    ThemePack(
        theme_ids=(1403,), keyword_en="sanguine", keyword_zh="渗出的", cover="Trickled Sanguin Blood.png", hard=True
    ),
    ThemePack(theme_ids=(1405,), keyword_en="dizzying", keyword_zh="缭乱的", cover="Dizzying Waves.png", hard=True),
    ThemePack(theme_ids=(1409,), keyword_en="pang", keyword_zh="沉于", cover="Sinking Pang.png", hard=True),
    ThemePack(theme_ids=(1411,), keyword_en="sigh", keyword_zh="叹息", cover="Deep Sigh.png", hard=True),
    ThemePack(theme_ids=(1413,), keyword_en="supply", keyword_zh="动力", cover="Rising Power Supply.png", hard=True),
    ThemePack(theme_ids=(1022,), keyword_en="four", keyword_zh="家族", cover="Four Houses and Greed.png", hard=True),
    ThemePack(
        theme_ids=(1019,), keyword_en="opening", keyword_zh="开园", cover="La Manchaland Reopening.png", hard=True
    ),
    ThemePack(
        theme_ids=(1020,), keyword_en="procession", keyword_zh="无尽的", cover="The Infinite Procession.png", hard=True
    ),
    ThemePack(
        theme_ids=(1012,),
        keyword_en="unchanging",
        keyword_zh="无改变",
        cover="The Unchanging.png",
        hard=True,
        ocr_aliases_en=("unch",),
    ),
    ThemePack(theme_ids=(1015,), keyword_en="evil", keyword_zh="定义为", cover="The Evil Defining.png", hard=True),
    ThemePack(theme_ids=(1018,), keyword_en="heartb", keyword_zh="心意相", cover="The Heartbreaking.png", hard=True),
    ThemePack(
        theme_ids=(1108, 1109, 1110, 1111, 1112, 1118),
        keyword_en="line",
        keyword_zh="号线",
        cover="Line 1.png",
        hard=True,
    ),
    ThemePack(theme_ids=(1302,), keyword_en="unbound", keyword_zh="解放的", cover="Unbound Wrath.png", hard=True),
    ThemePack(theme_ids=(1305,), keyword_en="tangling", keyword_zh="束缚的", cover="Tangling Lust.png", hard=True),
    ThemePack(theme_ids=(1308,), keyword_en="inert", keyword_zh="停滞的", cover="Inert Sloth.png", hard=True),
    ThemePack(
        theme_ids=(1311,), keyword_en="excessive", keyword_zh="漫溢的", cover="Excessive Gluttong.png", hard=True
    ),
    ThemePack(theme_ids=(1314,), keyword_en="sunk", keyword_zh="沉溺的", cover="Sunk Gloom.png", hard=True),
    ThemePack(theme_ids=(1317,), keyword_en="pride", keyword_zh="自以为", cover="Tyrannical Pride.png", hard=True),
    ThemePack(theme_ids=(1320,), keyword_en="pitiful", keyword_zh="凄惨的", cover="Pitiful Envy.png", hard=True),
    ThemePack(theme_ids=(1401,), keyword_en="haze", keyword_zh="摇曳", cover="Burning Haze.png", hard=True),
    ThemePack(theme_ids=(1402,), keyword_en="season", keyword_zh="盛火", cover="Season of the Flame.png", hard=True),
    ThemePack(
        theme_ids=(1404,),
        keyword_en="corpses",
        keyword_zh="血海",
        cover="Mountain of Corpses, Sea of Blood.png",
        hard=True,
    ),
    ThemePack(theme_ids=(1408,), keyword_en="might", keyword_zh="破竹", cover="Unrelenting Might.png", hard=True),
    ThemePack(theme_ids=(1410,), keyword_en="deluge", keyword_zh="沉沦泛", cover="Sinking Deluge.png", hard=True),
    ThemePack(theme_ids=(1412,), keyword_en="poised", keyword_zh="循环呼", cover="Poised Breathing.png", hard=True),
    ThemePack(theme_ids=(1021,), keyword_en="ending", keyword_zh="终焉", cover="The Dream Ending.png", hard=True),
    ThemePack(
        theme_ids=(1023,), keyword_en="witnessing", keyword_zh="观望", cover="The Surrendered Witnessing.png", hard=True
    ),
    ThemePack(theme_ids=(1025,), keyword_en="Text", keyword_zh="教材", cover="Textbook.png", hard=True),
    ThemePack(theme_ids=(1026,), keyword_en="Blade", keyword_zh="刀与作", cover="Blade and Artwork.png", hard=True),
    ThemePack(theme_ids=(1027,), keyword_en="Unsever", keyword_zh="割舍", cover="The Unsevering.png", hard=True),
    ThemePack(
        theme_ids=(3001,),
        keyword_en="Theb",
        keyword_zh="凤·皇",
        cover="The BE.png",
        hard=True,
        ocr_aliases_en=("b·e",),
        ocr_aliases_zh=("凤皇",),
    ),
    ThemePack(theme_ids=(1029,), keyword_en="anarchy", keyword_zh="纷繁", cover="An Anarchy of Colors.png", hard=True),
    ThemePack(theme_ids=(1030,), keyword_en="creed", keyword_zh="保存的", cover="Creed of Preservation.png", hard=True),
    ThemePack(theme_ids=(1031,), keyword_en="readvent", keyword_zh="重临", cover="Readvent of Gluttony.png", hard=True),
)

THEME_PACK_BY_KEYWORD: dict[str, ThemePack] = {
    keyword: pack for pack in THEME_PACKS for _, keywords in pack.weight_keys() for keyword in keywords
}


def set_theme_pack_weight(weights: MutableMapping[str, MutableMapping[str, int]], pack: ThemePack, weight: int) -> None:
    for section, keywords in pack.weight_keys():
        table = weights.get(section, {})
        for keyword in keywords:
            if keyword in table:
                table[keyword] = weight
