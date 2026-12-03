from collections.abc import MutableMapping
from dataclasses import dataclass

THEME_PACK_COVER_DIR = "./assets/app/theme_packs"


@dataclass(frozen=True)
class ThemePack:
    keyword_en: str
    keyword_zh: str
    cover: str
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
    ThemePack("forgot", "遗忘", "The Forgotten.png"),
    ThemePack("gambl", "赌徒", "Flat-broke Gamblers.png"),
    ThemePack("nagel", "钉与锤", "Nagel and Hammer.png", ocr_aliases_en=("nag",)),
    ThemePack("faith", "信仰", "Faith & Erosion.png"),
    ThemePack("unconf", "无作为", "The Unconfronting.png", ocr_aliases_zh=("未曾面对",)),
    ThemePack("workshop", "工坊", "Nest, Workshop, and Technology.png"),
    ThemePack("tearful", "落泪", "Tearful Things.png"),
    ThemePack("lake", "湖的", "Lake World.png"),
    ThemePack("dregs", "宅邸", "Dregs of the Manor.png"),
    ThemePack("certain", "某个世界", "A Certain World.png"),
    ThemePack("chick", "地狱鸡", "Hell's Chicken.png"),
    ThemePack("s.e.a", "海·边", "ASEA.png", ocr_aliases_zh=("海边",)),
    ThemePack("miracle", "区的奇", "Miracle in District 20 BokGak.png"),
    ThemePack("bullet", "句点", "Full-Stopped by a Bullet.png"),
    ThemePack("cleaved", "当斩", "To be Cleaved.png"),
    ThemePack("penetra", "穿刺者", "Piercers & Penetrators.png"),
    ThemePack("pierced", "当贯", "To be Pierced.png"),
    ThemePack("crushers", "粉碎者", "Crushers & Breakers.png"),
    ThemePack("repression", "情感压迫", "Emotional Repression.png"),
    ThemePack("addict", "沉迷的", "Addicting Lust.png"),
    ThemePack("seduct", "情感困惑", "Emotional Seduction.png"),
    ThemePack("dolen", "情感懒", "Emotional Indolence.png"),
    ThemePack("devoured", "吞噬的", "Devoured Gluttony.png", ocr_aliases_en=("dev",)),
    ThemePack("cravi", "情感饥渴", "Emotional Craving.png"),
    ThemePack("degraded", "落的忧", "Degraded Gloom.png", ocr_aliases_en=("deg",)),
    ThemePack("subserv", "情感屈从", "Emotional Subservience.png"),
    ThemePack("nsignif", "寒微", "Insignificant Envy.png"),
    ThemePack("judgment", "情感评判", "Emotional Judgment.png"),
    ThemePack("outcast", "无归属", "The Outcast.png"),
    ThemePack("crushed", "当碎", "To be Crushed.png", ocr_aliases_en=("shed",)),
    ThemePack("automated", "自动", "Automated Factory.png"),
    ThemePack("spring", "琢春", "Spring Cultivation BokGak.png", ocr_aliases_zh=("切琢",)),
    ThemePack("unloving", "无慈悲", "The Unloving.png", ocr_aliases_zh=("无法去爱",)),
    ThemePack("flowers", "落花", "Falling Flowers.png"),
    ThemePack("abyss", "伏行", "Crawling Abyss.png"),
    ThemePack("bones", "骨断", "Vield My Flesh to Claim Their Bones BokGak.png"),
    ThemePack("time", "时间杀人", "Timekilling Time BokGak.png"),
    ThemePack("warp", "谋杀", "Marder on.the WARP Express BokGak.png"),
    ThemePack("violet", "紫罗兰", "The Moon of Violet.png"),
    ThemePack("dicers", "斩切", "Slicers & Dicers.png"),
    ThemePack("repressed", "压抑的", "Repressed Wrath.png", ocr_aliases_en=("ssed",)),
    ThemePack("treadwheel", "空转", "Treadwheel Sloth.png", ocr_aliases_en=("tread",)),
    ThemePack("flood", "沉溺者", "Emotional Flood.png"),
    ThemePack("vain", "虚张声势", "Vain Pride.png"),
    ThemePack("check", "体检", "LCB Regular Checkup BokGak.png", ocr_aliases_zh=("体险",)),
    ThemePack("sweep", "清扫", "Nocturnal Sweeping BokGak.png"),
    ThemePack("Hatred", "绝望", "Hatred and Despair.png"),
    ThemePack("Wander", "彷徨", "Charm,Wander,Doubt.png"),
    ThemePack("dusk", "黄昏", "The Dusk of Amber.png"),
    ThemePack("thread", "绞丝", "Twining Threads.png"),
    ThemePack("compassion", "巡礼", "Pilgrimage of Compassion.png"),
    ThemePack("mnestic", "经验", "Experience Memory.png", ocr_aliases_en=("mne",)),
    ThemePack("campout", "开店", "Storefront Campout.png"),
    ThemePack("unknown", "未知", "Unknown.png"),
    ThemePack("seismic", "地震", "Abnormal Seismi Zone.png", hard=True),
    ThemePack("external", "破坏性", "Crushing External Force.png", hard=True, ocr_aliases_en=("xte",)),
    ThemePack("thunder", "电闪雷鸣", "Thunder and Lightning.png", hard=True),
    ThemePack("sanguine", "渗出的", "Trickled Sanguin Blood.png", hard=True),
    ThemePack("dizzying", "缭乱的", "Dizzying Waves.png", hard=True),
    ThemePack("pang", "沉于", "Sinking Pang.png", hard=True),
    ThemePack("sigh", "叹息", "Deep Sigh.png", hard=True),
    ThemePack("supply", "动力", "Rising Power Supply.png", hard=True),
    ThemePack("four", "家族", "Four Houses and Greed.png", hard=True),
    ThemePack("opening", "开园", "La Manchaland Reopening.png", hard=True),
    ThemePack("procession", "无尽的", "The Infinite Procession.png", hard=True),
    ThemePack("unchanging", "无改变", "The Unchanging.png", hard=True, ocr_aliases_en=("unch",)),
    ThemePack("evil", "定义为", "The Evil Defining.png", hard=True),
    ThemePack("heartb", "心意相", "The Heartbreaking.png", hard=True),
    ThemePack("line", "号线", "Line 1.png", hard=True),
    ThemePack("unbound", "解放的", "Unbound Wrath.png", hard=True),
    ThemePack("tangling", "束缚的", "Tangling Lust.png", hard=True),
    ThemePack("inert", "停滞的", "Inert Sloth.png", hard=True),
    ThemePack("excessive", "漫溢的", "Excessive Gluttong.png", hard=True),
    ThemePack("sunk", "沉溺的", "Sunk Gloom.png", hard=True),
    ThemePack("pride", "自以为", "Tyrannical Pride.png", hard=True),
    ThemePack("pitiful", "凄惨的", "Pitiful Envy.png", hard=True),
    ThemePack("haze", "摇曳", "Burning Haze.png", hard=True),
    ThemePack("season", "盛火", "Season of the Flame.png", hard=True),
    ThemePack("corpses", "血海", "Mountain of Corpses, Sea of Blood.png", hard=True),
    ThemePack("might", "破竹", "Unrelenting Might.png", hard=True),
    ThemePack("deluge", "沉沦泛", "Sinking Deluge.png", hard=True),
    ThemePack("poised", "循环呼", "Poised Breathing.png", hard=True),
    ThemePack("ending", "终焉", "The Dream Ending.png", hard=True),
    ThemePack("witnessing", "观望", "The Surrendered Witnessing.png", hard=True),
    ThemePack("Text", "教材", "Textbook.png", hard=True),
    ThemePack("Blade", "刀与作", "Blade and Artwork.png", hard=True),
    ThemePack("Unsever", "割舍", "The Unsevering.png", hard=True),
    ThemePack("Theb", "凤·皇", "The BE.png", hard=True, ocr_aliases_en=("b·e",), ocr_aliases_zh=("凤皇",)),
    ThemePack("anarchy", "纷繁", "An Anarchy of Colors.png", hard=True),
    ThemePack("creed", "保存的", "Creed of Preservation.png", hard=True),
    ThemePack("readvent", "暴食", "Readvent of Gluttony.png", hard=True),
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
