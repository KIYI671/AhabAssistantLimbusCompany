# 应用 UI 配置
from PySide6.QtCore import QT_TRANSLATE_NOOP, QCoreApplication
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication
from qfluentwidgets import qconfig

# 全局字体配置
FONT_FAMILIES = [
    "Segoe UI",  # Windows 现代UI字体
    "Microsoft YaHei",  # 微软雅黑
    "微软雅黑",  # 微软雅黑中文名
    "Noto Sans CJK SC",  # 跨平台中文字体
    "sans-serif",  # 最后回退到无衬线字体
    "SansSerif",  # 无衬线字体另一个名称
    "SimSun",  # 宋体
]

# 桌面分身对话框的局部配色：按主题取色，深色下适当提亮保证对比度。
# 状态点是语义色（已连接/连接中/未连接），画面区固定深色（RDP 画面本身）。
TWIN_STATUS_COLORS = {
    "dark": {
        "connected": "#3ddc84",
        "connecting": "#f0b95c",
        "idle": "#8a9099",
        "screen_bg": "#141414",
        "screen_border": "#545454",
    },
    "light": {
        "connected": "#2ab36a",
        "connecting": "#e8a33d",
        "idle": "#9aa0a6",
        "screen_bg": "#1a1a1a",
        "screen_border": "#c0c0c0",
    },
}


def get_twin_status_color(is_dark: bool, name: str) -> str:
    """获取桌面分身状态点/画面框的指定主题色。"""
    return TWIN_STATUS_COLORS["dark" if is_dark else "light"][name]


def apply_font_config():
    """应用全局字体配置"""
    qconfig.fontFamilies.value = FONT_FAMILIES
    # 普通 Qt 控件用应用默认字体，Windows 上默认只有 Segoe UI，汉字会回退成日文字形，所以也加上中文字体
    app = QApplication.instance()
    if app is not None:
        font = app.font()
        font.setFamilies(FONT_FAMILIES)
        app.setFont(font)


# 星光加成配置
STARLIGHT_BONUS_NAMES = [
    QT_TRANSLATE_NOOP("CustomizeSettingsModule", "起始之星"),
    QT_TRANSLATE_NOOP("CustomizeSettingsModule", "层积星云"),
    QT_TRANSLATE_NOOP("CustomizeSettingsModule", "星际旅行"),
    QT_TRANSLATE_NOOP("CustomizeSettingsModule", "倾落的流星雨"),
    QT_TRANSLATE_NOOP("CustomizeSettingsModule", "双星商店"),
    QT_TRANSLATE_NOOP("CustomizeSettingsModule", "卫星商店"),
    QT_TRANSLATE_NOOP("CustomizeSettingsModule", "星云的宠爱"),
    QT_TRANSLATE_NOOP("CustomizeSettingsModule", "星芒的引导"),
    QT_TRANSLATE_NOOP("CustomizeSettingsModule", "偶然的彗星"),
    QT_TRANSLATE_NOOP("CustomizeSettingsModule", "全面的可能性"),
]

STARLIGHT_BONUS_COSTS = [10, 10, 20, 20, 30, 30, 40, 40, 50, 60]

STARLIGHT_BONUS_TIPS = [
    {
        "buff": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff：\n初始经费 +150\n主题卡包出现数量 +1\n商店里展出的饰品数量 +1\n可免费进行商店普通刷新 1次",
        ),
        "buff+": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff+：\n初始经费 \\yellow{+250}\n主题卡包出现数量 +1\n商店里展出的饰品数量 +1\n可免费进行商店普通刷新 1次",
        ),
        "buff++": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff++：\n初始经费 \\yellow{+250}\n主题卡包出现数量 +1\n商店里展出的饰品数量 +1\n可免费进行商店普通刷新 \\yellow{2次}",
        ),
    },
    {
        "buff": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff：\n进入下个阶段时，增加当前经费的10%(最多100)\n售卖饰品所得经费增加50%(每个商店1次)",
        ),
        "buff+": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff+：\n进入下个阶段时，增加当前经费的\\yellow{20%(最多125)}\n售卖饰品所得经费增加\\yellow{75%(每个商店1次)}",
        ),
        "buff++": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff++：\n进入下个阶段时，增加当前经费的\\yellow{30%(最多150)}\n售卖饰品所得经费增加\\yellow{100%(每个商店1次)}",
        ),
    },
    {
        "buff": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff：\n主题卡包出现数量 +1\n主题卡包刷新次数 +2\n选择未记录的主题卡包时，所有人格等级 +3(最多9级)",
        ),
        "buff+": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff+：\n主题卡包出现数量 +1\n主题卡包刷新次数 \\yellow{+3}\n选择未记录的主题卡包时，所有人格等级 +3(最多9级)\n\\yellow{如果解锁了45个及以上主题卡包图鉴中的主题卡包，获得1层拼点威力提升}",
        ),
        "buff++": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff++：\n主题卡包出现数量 +1\n主题卡包刷新次数 \\yellow{+4}\n选择未记录的主题卡包时，所有人格等级 +3(最多9级)\n\\yellow{如果解锁了45个及以上主题卡包图鉴中的主题卡包，获得2层拼点威力提升}",
        ),
    },
    {
        "buff": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff：\n初始经费 +400\n初始饰品可选择数 +1",
        ),
        "buff+": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff+：\n初始经费 \\yellow{+500}\n初始饰品可选择数 +1\n\\yellow{选择遭遇战奖励卡中的星芒选项时，经费 +75}",
        ),
        "buff++": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff++：\n初始经费 \\yellow{+700}\n初始饰品可选择数 +1\n\\yellow{选择遭遇战奖励卡中的星芒选项时，经费 +150}",
        ),
    },
    {
        "buff": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff：\n商店里展出的饰品数量 +1\n战斗胜利时获得的经费 +20%\n提升商店里更高等级饰品的展出概率",
        ),
        "buff+": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff+：\n商店里展出的饰品数量 +1\n战斗胜利时获得的经费 \\yellow{+30%}\n提升商店里更高等级饰品的展出概率\n\\yellow{进入商店时，获得等同于当前持有的饰品等级之和的经费(最多75)}",
        ),
        "buff++": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff++：\n商店里展出的饰品数量 +1\n战斗胜利时获得的经费 \\yellow{+40%}\n提升商店里更高等级饰品的展出概率\n\\yellow{进入商店时，获得等同于当前持有的饰品等级之和的经费(最多150)}",
        ),
    },
    {
        "buff": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff：\n可免费进行商店关键词刷新 1次\n进入第1层时，随机获得1件1级饰品",
        ),
        "buff+": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff+：\n可免费进行商店关键词刷新 1次\n进入第1层时，随机获得\\yellow{2件}1级饰品\n\\yellow{特殊商店出现概率 +10%}",
        ),
        "buff++": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff++：\n可免费进行商店关键词刷新 \\yellow{2次}\n进入第1层时，随机获得\\yellow{3件}1级饰品\n\\yellow{特殊商店出现概率 +25%}",
        ),
    },
    {
        "buff": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff：\n进入第1层时，人格等级 +3\n通过阶段时，人格等级 +1(最多+5)",
        ),
        "buff+": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff+：\n进入第1层时，人格等级 +3\n通过阶段时，人格等级 +1\\yellow{(最多+9)}",
        ),
        "buff++": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff++：\n进入第1层时，人格等级 +3\n\\yellow{进入第6层时，人格等级 +3}\n通过阶段时，人格等级 +1\\yellow{(最多+9)}",
        ),
    },
    {
        "buff": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff：\n最大速度值 +2\n获得1层 拼点威力提升\n获得1层 伤害强化\n获得1层 守护",
        ),
        "buff+": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff+：\n最大速度值 \\yellow{+3}\n获得\\yellow{2层} 拼点威力提升\n获得1层 伤害强化\n获得1层 守护",
        ),
        "buff++": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff++：\n最大速度值 \\yellow{+3}\n获得\\yellow{2层} 拼点威力提升\n获得\\yellow{2层} 伤害强化\n获得\\yellow{2层} 守护",
        ),
    },
    {
        "buff": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff：\n进入商店时，随机获得1件3级及以下的合成/售卖专用饰品\n进入第3层时，随机获得1件3级饰品\n合成时，随机获得比合成产物(3级及以上)低2级的饰品(每个商店最多1次)",
        ),
        "buff+": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff+：\n进入商店时，随机获得1件3级及以下的合成・售卖专用E.G.O饰品\n第5层及以下：\\yellow{1~3级}\n第6层及以上：\\yellow{2~3级}\n进入第3层\\yellow{与第5层}时，随机获得1件所选关键词的3级E.G.O饰品\n合成时，可随机获得比合成产物(3级及以上)低2级的E.G.O饰品(每个商店1次)",
        ),
        "buff++": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff++：\n进入商店时，随机获得1件3级及以下的合成・售卖专用E.G.O饰品\n第5层及以下：\\yellow{2~3级}\n第6层及以上：\\yellow{3~4级}\n进入第3层、第5层\\yellow{与第7层}时，随机获得1件所选关键词的\\yellow{4级}E.G.O饰品\n合成时，可随机获得比合成产物(3级及以上)低\\yellow{1级}的E.G.O饰品(每个商店1次)",
        ),
    },
    {
        "buff": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff：\n主题卡包出现数量 +1\n初始饰品可选择数 +1\n进入镜像迷宫时，选择获得1件所选关键词对应的随机3级饰品(若无该等级的饰品，则会出现更低等级的饰品)\n进入镜像迷宫时，获得1个黯淡的残影",
        ),
        "buff+": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff+：\n主题卡包出现数量 +1\n初始饰品可选择数 +1\n进入镜像迷宫时，选择获得\\yellow{2件}所选关键词对应的随机3级饰品(若无该等级的饰品，则会出现更低等级的饰品)\n进入镜像迷宫时，获得1个黯淡的残影、\\yellow{1个微茫的残影}",
        ),
        "buff++": QT_TRANSLATE_NOOP(
            "StarlightBonus",
            "buff++：\n主题卡包出现数量 +1\n初始饰品可选择数 +1\n进入镜像迷宫时，选择获得\\yellow{3件}所选关键词对应的随机3级饰品(若无该等级的饰品，则会出现更低等级的饰品)\n进入镜像迷宫时，获得1个黯淡的残影、\\yellow{1个微茫的残影}与\\yellow{1个闪耀的残影}",
        ),
    },
]

STARLIGHT_BONUS_NAMES_EN = [
    "Star of the Beginning",
    "Cumulating Starcloud",
    "Interstellar Travel",
    "Star-shower",
    "Binary Star-shop",
    "Moon Star-shop",
    "Favor of the Nebulae",
    "Starlight Guidance",
    "Chance Comet",
    "Perfected Possibility",
]

STARLIGHT_ACTION_LABELS_EN = {
    "全选": "Select All",
    "清空": "Clear",
}


def _is_starlight_english(language: str | None) -> bool:
    return str(language or "").lower().startswith("en")


def get_starlight_bonus_name(index: int, language: str | None = None) -> str:
    names = STARLIGHT_BONUS_NAMES_EN if _is_starlight_english(language) else STARLIGHT_BONUS_NAMES
    return names[index]


def get_starlight_action_label(text: str, language: str | None = None) -> str:
    if _is_starlight_english(language):
        return STARLIGHT_ACTION_LABELS_EN.get(text, text)
    return text


def get_starlight_bonus_tips(index: int) -> dict[str, str]:
    return {
        level: QCoreApplication.translate("StarlightBonus", description)
        for level, description in STARLIGHT_BONUS_TIPS[index].items()
    }


STARLIGHT_TOTAL_COST_STYLES = {
    "light": """
        QLabel#starlightTotalCostLabel {
            background: transparent;
            border: none;
            color: rgba(0, 0, 0, 0.82);
            font-size: 18px;
            font-weight: 600;
        }
    """,
    "dark": """
        QLabel#starlightTotalCostLabel {
            background: transparent;
            border: none;
            color: rgba(255, 255, 255, 0.92);
            font-size: 18px;
            font-weight: 600;
        }
    """,
}


def get_starlight_total_cost_qss() -> tuple[str, str]:
    return STARLIGHT_TOTAL_COST_STYLES["light"], STARLIGHT_TOTAL_COST_STYLES["dark"]


STARLIGHT_COST_LABEL_STYLES = {
    "light": """
        QLabel {
            background: transparent;
            border: none;
            color: rgba(0, 0, 0, 0.82);
            font-size: 11px;
            font-weight: 500;
        }
    """,
    "dark": """
        QLabel {
            background: transparent;
            border: none;
            color: rgba(255, 255, 255, 0.92);
            font-size: 11px;
            font-weight: 500;
        }
    """,
}

STARLIGHT_TOOLTIP_STYLES = {
    "light": """
        QFrame#starlightToolTipPopup {
            background-color: rgb(255, 255, 255);
            border: 1px solid rgba(0, 0, 0, 38);
            border-radius: 6px;
        }
        QLabel#starlightToolTipText {
            background: transparent;
            border: none;
            color: rgba(0, 0, 0, 0.82);
            padding: 0;
        }
    """,
    "dark": """
        QFrame#starlightToolTipPopup {
            background-color: rgb(45, 45, 45);
            border: 1px solid rgba(255, 255, 255, 46);
            border-radius: 6px;
        }
        QLabel#starlightToolTipText {
            background: transparent;
            border: none;
            color: rgba(255, 255, 255, 0.92);
            padding: 0;
        }
    """,
}

STARLIGHT_LEVEL_BUTTON_STYLES = {
    "light": """
        QPushButton {
            border: none;
            background: transparent;
            padding: 5px 6px;
            min-height: 32px;
            color: rgba(0, 0, 0, 0.82);
            font-size: 13px;
        }
        QPushButton:hover {
            background: transparent;
        }
        QPushButton:checked {
            color: rgba(0, 0, 0, 0.82);
        }
        QPushButton[segment="left"] {
            padding-right: 24px;
        }
    """,
    "dark": """
        QPushButton {
            border: none;
            background: transparent;
            padding: 5px 6px;
            min-height: 32px;
            color: rgba(255, 255, 255, 0.92);
            font-size: 13px;
        }
        QPushButton:hover {
            background: transparent;
        }
        QPushButton:checked {
            color: rgba(255, 255, 255, 0.92);
        }
        QPushButton[segment="left"] {
            padding-right: 24px;
        }
    """,
}

STARLIGHT_SELECTOR_STYLES = {
    "light": "StarlightLevelSelector { background: transparent; }",
    "dark": "StarlightLevelSelector { background: transparent; }",
}

STARLIGHT_PAINT_COLORS = {
    "light": {
        "empty": (120, 120, 120, 20),
        "left": (255, 143, 161, 150),
        "middle": (224, 76, 76, 175),
        "right": (190, 38, 52, 195),
    },
    "dark": {
        "empty": (255, 255, 255, 18),
        "left": (255, 182, 193, 70),
        "middle": (214, 96, 96, 88),
        "right": (170, 32, 44, 130),
    },
}


def get_starlight_cost_label_qss() -> tuple[str, str]:
    return STARLIGHT_COST_LABEL_STYLES["light"], STARLIGHT_COST_LABEL_STYLES["dark"]


def get_starlight_tooltip_qss() -> tuple[str, str]:
    return STARLIGHT_TOOLTIP_STYLES["light"], STARLIGHT_TOOLTIP_STYLES["dark"]


def get_starlight_level_button_qss() -> tuple[str, str]:
    return STARLIGHT_LEVEL_BUTTON_STYLES["light"], STARLIGHT_LEVEL_BUTTON_STYLES["dark"]


def get_starlight_selector_qss() -> tuple[str, str]:
    return STARLIGHT_SELECTOR_STYLES["light"], STARLIGHT_SELECTOR_STYLES["dark"]


def get_starlight_paint_colors(is_dark: bool) -> dict[str, QColor]:
    style = STARLIGHT_PAINT_COLORS["dark"] if is_dark else STARLIGHT_PAINT_COLORS["light"]
    default_line_color = QColor(120, 120, 120, 105)
    return {
        "border": default_line_color,
        "divider": default_line_color,
        "empty": QColor(*style["empty"]),
        "left": QColor(*style["left"]),
        "middle": QColor(*style["middle"]),
        "right": QColor(*style["right"]),
    }
