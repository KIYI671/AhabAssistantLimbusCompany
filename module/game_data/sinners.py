from dataclasses import dataclass

from module.game_data.names import LocalizedName


@dataclass(frozen=True)
class SinnerSpec:
    key: str
    name: LocalizedName
    # 零协会汉化下游戏内罪人名的片段，OCR 用它匹配
    ocr_name_zh: str


# 顺序即 TeamSetting.chosen_sinners / sinner_order 的下标
SINNERS: tuple[SinnerSpec, ...] = (
    SinnerSpec("YiSang", LocalizedName(en="Yi Sang", zh="李箱"), ocr_name_zh="李箱"),
    SinnerSpec("Faust", LocalizedName(en="Faust", zh="浮士德"), ocr_name_zh="浮士"),
    SinnerSpec("DonQuixote", LocalizedName(en="Don Quixote", zh="堂吉诃德"), ocr_name_zh="堂吉"),
    SinnerSpec("Ryoshu", LocalizedName(en="Ryōshū", zh="良秀"), ocr_name_zh="良秀"),
    SinnerSpec("Meursault", LocalizedName(en="Meursault", zh="默尔索"), ocr_name_zh="默尔"),
    SinnerSpec("HongLu", LocalizedName(en="Hong Lu", zh="鸿璐"), ocr_name_zh="鸿璐"),
    SinnerSpec("Heathcliff", LocalizedName(en="Heathcliff", zh="希斯克利夫"), ocr_name_zh="希斯"),
    SinnerSpec("Ishmael", LocalizedName(en="Ishmael", zh="以实玛利"), ocr_name_zh="以实"),
    SinnerSpec("Rodion", LocalizedName(en="Rodion", zh="罗佳"), ocr_name_zh="罗佳"),
    SinnerSpec("Sinclair", LocalizedName(en="Sinclair", zh="辛克莱"), ocr_name_zh="辛克"),
    SinnerSpec("Outis", LocalizedName(en="Outis", zh="奥提斯"), ocr_name_zh="提斯"),
    SinnerSpec("Gregor", LocalizedName(en="Gregor", zh="格里高尔"), ocr_name_zh="格里"),
)

SINNER_INDEX: dict[str, int] = {sinner.key: index for index, sinner in enumerate(SINNERS)}
