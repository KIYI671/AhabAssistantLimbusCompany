from enum import StrEnum

from module.game_data.names import LocalizedName


class StatusKeyword(StrEnum):
    """技能叠加的状态；wiki.gg 叫 Keyword Status Effects，游戏数据在 BattleKeywords"""

    BURN = "burn"
    BLEED = "bleed"
    TREMOR = "tremor"
    RUPTURE = "rupture"
    SINKING = "sinking"
    POISE = "poise"
    CHARGE = "charge"


class AttackType(StrEnum):
    SLASH = "slash"
    PIERCE = "pierce"
    BLUNT = "blunt"


class General(StrEnum):
    GENERAL = "general"


EgoGiftKeyword = StatusKeyword | AttackType | General
TeamSystem = StatusKeyword | AttackType

# 游戏里饰品体系按钮的顺序：沉沦在呼吸法前面，泛用在最后
EGO_GIFT_KEYWORDS: tuple[EgoGiftKeyword, ...] = (*StatusKeyword, *AttackType, *General)
TEAM_SYSTEMS: tuple[TeamSystem, ...] = (*StatusKeyword, *AttackType)

# 中文 OCR 直接用 zh 匹配游戏内的体系名
KEYWORD_NAMES: dict[EgoGiftKeyword, LocalizedName] = {
    StatusKeyword.BURN: LocalizedName(en="Burn", zh="烧伤"),
    StatusKeyword.BLEED: LocalizedName(en="Bleed", zh="流血"),
    StatusKeyword.TREMOR: LocalizedName(en="Tremor", zh="震颤"),
    StatusKeyword.RUPTURE: LocalizedName(en="Rupture", zh="破裂"),
    StatusKeyword.SINKING: LocalizedName(en="Sinking", zh="沉沦"),
    StatusKeyword.POISE: LocalizedName(en="Poise", zh="呼吸法"),
    StatusKeyword.CHARGE: LocalizedName(en="Charge", zh="充能"),
    AttackType.SLASH: LocalizedName(en="Slash", zh="斩击"),
    AttackType.PIERCE: LocalizedName(en="Pierce", zh="突刺"),
    AttackType.BLUNT: LocalizedName(en="Blunt", zh="打击"),
    General.GENERAL: LocalizedName(en="General", zh="泛用"),
}
