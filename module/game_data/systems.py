from dataclasses import dataclass

from module.game_data.names import LocalizedName


@dataclass(frozen=True)
class SystemSpec:
    key: str
    # 中文 OCR 直接用 name.zh 匹配游戏内的体系名
    name: LocalizedName


# 顺序即 TeamSetting.team_system / second_system_select 等字段存的下标
SYSTEMS: tuple[SystemSpec, ...] = (
    SystemSpec("burn", LocalizedName(en="Burn", zh="烧伤")),
    SystemSpec("bleed", LocalizedName(en="Bleed", zh="流血")),
    SystemSpec("tremor", LocalizedName(en="Tremor", zh="震颤")),
    SystemSpec("rupture", LocalizedName(en="Rupture", zh="破裂")),
    SystemSpec("poise", LocalizedName(en="Poise", zh="呼吸")),
    SystemSpec("sinking", LocalizedName(en="Sinking", zh="沉沦")),
    SystemSpec("charge", LocalizedName(en="Charge", zh="充能")),
    SystemSpec("slash", LocalizedName(en="Slash", zh="斩击")),
    SystemSpec("pierce", LocalizedName(en="Pierce", zh="突刺")),
    SystemSpec("blunt", LocalizedName(en="Blunt", zh="打击")),
)

SYSTEM_BY_KEY: dict[str, SystemSpec] = {system.key: system for system in SYSTEMS}

# 游戏里体系的排列顺序（沉沦在呼吸前面），与上面存配置用的下标顺序不同
SYSTEMS_IN_GAME_ORDER: tuple[SystemSpec, ...] = tuple(
    SYSTEM_BY_KEY[key]
    for key in ("burn", "bleed", "tremor", "rupture", "sinking", "poise", "charge", "slash", "pierce", "blunt")
)

# 观测 EGO 饰品界面的体系按钮，下标即游戏里第几个按钮
OBSERVE_SYSTEMS: tuple[SystemSpec, ...] = (
    *SYSTEMS_IN_GAME_ORDER,
    SystemSpec("general", LocalizedName(en="General", zh="泛用")),
)
