from dataclasses import dataclass


@dataclass(frozen=True)
class SystemSpec:
    key: str
    ocr_name_zh: str


# 顺序即 TeamSetting.team_system / second_system_select 等字段存的下标
SYSTEMS: tuple[SystemSpec, ...] = (
    SystemSpec("burn", "烧伤"),
    SystemSpec("bleed", "流血"),
    SystemSpec("tremor", "震颤"),
    SystemSpec("rupture", "破裂"),
    SystemSpec("poise", "呼吸"),
    SystemSpec("sinking", "沉沦"),
    SystemSpec("charge", "充能"),
    SystemSpec("slash", "斩击"),
    SystemSpec("pierce", "突刺"),
    SystemSpec("blunt", "打击"),
)
