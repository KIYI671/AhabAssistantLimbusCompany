from dataclasses import dataclass


@dataclass(frozen=True)
class SinnerSpec:
    key: str
    ocr_name_zh: str


# 顺序即 TeamSetting.chosen_sinners / sinner_order 的下标
SINNERS: tuple[SinnerSpec, ...] = (
    SinnerSpec("YiSang", "李箱"),
    SinnerSpec("Faust", "浮士"),
    SinnerSpec("DonQuixote", "堂吉"),
    SinnerSpec("Ryoshu", "良秀"),
    SinnerSpec("Meursault", "默尔"),
    SinnerSpec("HongLu", "鸿璐"),
    SinnerSpec("Heathcliff", "希斯"),
    SinnerSpec("Ishmael", "以实"),
    SinnerSpec("Rodion", "罗佳"),
    SinnerSpec("Sinclair", "辛克"),
    SinnerSpec("Outis", "提斯"),
    SinnerSpec("Gregor", "格里"),
)
