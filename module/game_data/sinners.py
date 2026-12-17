from dataclasses import dataclass

from module.game_data.names import LocalizedName


@dataclass(frozen=True)
class SinnerSpec:
    # TeamSetting.chosen_sinners / sinner_order 的下标，也是编队界面的格子顺序
    slot: int
    # 游戏内罪人编号；10 号是但丁，不上场，所以辛克莱起编号比格子位置大 2
    number: int
    key: str
    name: LocalizedName
    # 零协会汉化下游戏内罪人名的片段，OCR 用它匹配
    ocr_name_zh: str


SINNERS: tuple[SinnerSpec, ...] = tuple(
    SinnerSpec(slot, number, key, LocalizedName(en=en, zh=zh), ocr_name_zh=ocr)
    for slot, (number, key, en, zh, ocr) in enumerate(
        [
            (1, "YiSang", "Yi Sang", "李箱", "李箱"),
            (2, "Faust", "Faust", "浮士德", "浮士"),
            (3, "DonQuixote", "Don Quixote", "堂吉诃德", "堂吉"),
            (4, "Ryoshu", "Ryōshū", "良秀", "良秀"),
            (5, "Meursault", "Meursault", "默尔索", "默尔"),
            (6, "HongLu", "Hong Lu", "鸿璐", "鸿璐"),
            (7, "Heathcliff", "Heathcliff", "希斯克利夫", "希斯"),
            (8, "Ishmael", "Ishmael", "以实玛利", "以实"),
            (9, "Rodion", "Rodion", "罗佳", "罗佳"),
            (11, "Sinclair", "Sinclair", "辛克莱", "辛克"),
            (12, "Outis", "Outis", "奥提斯", "提斯"),
            (13, "Gregor", "Gregor", "格里高尔", "格里"),
        ]
    )
)

SINNER_BY_KEY: dict[str, SinnerSpec] = {sinner.key: sinner for sinner in SINNERS}
