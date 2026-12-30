from dataclasses import dataclass, fields
from enum import IntEnum
from string import Template

from PySide6.QtGui import QColor
from qfluentwidgets import isDarkTheme, themeColor

# 尺寸
TITLE_BAR_HEIGHT = 32


class Spacing(IntEnum):
    XS = 4
    S = 8
    M = 12
    L = 16
    XL = 24
    XXL = 32


class Radius(IntEnum):
    # 与 qfluentwidgets 自带控件对齐：PushButton / LineEdit / CardWidget 为 5，Flyout / ElevatedCard 为 8
    SMALL = 4
    CONTROL = 5
    OVERLAY = 8


class FontSize(IntEnum):
    """字号（px）；CAPTION / BODY / SUBTITLE / TITLE 与 qfluentwidgets 的 CaptionLabel、BodyLabel、SubtitleLabel、TitleLabel 一致"""

    CAPTION = 12
    BODY = 14
    BODY_LARGE = 16
    SUBTITLE = 20
    KEYCAP = 24
    TITLE = 28


# 配色
@dataclass(frozen=True, slots=True)
class ThemePalette:
    text_primary: QColor
    text_secondary: QColor
    text_muted: QColor
    icon_secondary: QColor
    window: QColor
    surface: QColor
    surface_subtle: QColor
    fill_subtle: QColor
    fill_hover: QColor
    fill_selected: QColor
    divider: QColor
    border: QColor
    border_group: QColor
    border_strong: QColor
    attention: QColor
    farming_border: QColor
    farming_tint: QColor
    farming_start: QColor


def _light_palette() -> ThemePalette:
    return ThemePalette(
        text_primary=QColor("#000000"),
        text_secondary=QColor(0, 0, 0, 185),
        text_muted=QColor(0, 0, 0, 140),
        icon_secondary=QColor("#787878"),
        window=QColor("#ffffff"),
        surface=QColor("#ffffff"),
        surface_subtle=QColor("#f5f5f5"),
        fill_subtle=QColor(0, 0, 0, 8),
        fill_hover=QColor(0, 0, 0, 15),
        fill_selected=QColor(0, 0, 0, 23),
        divider=QColor(0, 0, 0, 26),
        border=QColor(0, 0, 0, 46),
        border_group=QColor(0, 0, 0, 64),
        border_strong=QColor("#c0c0c0"),
        attention=QColor("#dc2626"),
        farming_border=QColor("#dadcdf"),
        farming_tint=QColor("#fbeeee"),
        farming_start=QColor("#a20c14"),
    )


def _dark_palette() -> ThemePalette:
    return ThemePalette(
        text_primary=QColor("#ffffff"),
        text_secondary=QColor(255, 255, 255, 195),
        text_muted=QColor(255, 255, 255, 140),
        icon_secondary=QColor("#a0a0a0"),
        window=QColor("#1c1c1c"),
        surface=QColor("#1e1e1e"),
        surface_subtle=QColor("#2d2d2d"),
        fill_subtle=QColor(255, 255, 255, 13),
        fill_hover=QColor(255, 255, 255, 20),
        fill_selected=QColor(255, 255, 255, 31),
        divider=QColor(255, 255, 255, 26),
        border=QColor(255, 255, 255, 51),
        border_group=QColor(255, 255, 255, 64),
        border_strong=QColor("#545454"),
        attention=QColor("#f87171"),
        farming_border=QColor("#47474a"),
        farming_tint=QColor("#452d30"),
        farming_start=QColor("#ab1b22"),
    )


def theme_palette(is_dark: bool | None = None) -> ThemePalette:
    # 每次都新建：QColor 是可变对象，共享实例会被调用方的 setAlpha() 等改掉
    if is_dark is None:
        is_dark = isDarkTheme()
    return _dark_palette() if is_dark else _light_palette()


def attention_markup(text: str) -> str:
    # 文案和翻译里用 <font color=red> 标出要提醒的字。纯红只点亮红色子像素，ClearType 下比白字糊，
    # 深色底上对比度也只有 3.5:1，所以显示时换成当前主题的 attention 色
    return text.replace("color=red", f"color={theme_palette().attention.name()}")


# 强调色
class AccentTone(IntEnum):
    """强调色的深浅档，值是强调色所占的百分比，其余部分混白色；越往后越浅"""

    FULL = 100
    SOFT = 60
    PALE = 30


def accent_tone(tone: AccentTone, accent: QColor | None = None) -> QColor:
    # 不用 ThemeColor.LIGHT_1/2/3：浅色主题下它们只把亮度乘 1.05，深红强调色几乎看不出变化
    if accent is None:
        accent = themeColor()
    weight = tone / 100
    return QColor.fromRgbF(*(c * weight + (1 - weight) for c in (accent.redF(), accent.greenF(), accent.blueF())))


def accent_tint(accent: QColor | None = None, is_dark: bool | None = None) -> QColor:
    if accent is None:
        accent = themeColor()
    if is_dark is None:
        is_dark = isDarkTheme()
    tint = QColor(accent)
    tint.setAlpha(40 if is_dark else 28)
    return tint


def _relative_luminance(color: QColor) -> float:
    # W3C WCAG 2.x 相对亮度算法：先做 sRGB 去 gamma 线性化，再按人眼 RGB 权重加权
    def lin(c: float) -> float:
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    return 0.2126 * lin(color.redF()) + 0.7152 * lin(color.greenF()) + 0.0722 * lin(color.blueF())


def on_accent(accent: QColor | None = None) -> QColor:
    # 按 WCAG 2.x 对比度公式 (L1+0.05)/(L2+0.05)，选在 accent 强调色上对比度更高的黑/白前景色
    if accent is None:
        accent = themeColor()
    luminance = _relative_luminance(accent)
    contrast_white = 1.05 / (luminance + 0.05)
    contrast_black = (luminance + 0.05) / 0.05
    return QColor(255, 255, 255) if contrast_white >= contrast_black else QColor(0, 0, 0)


# QSS 模板
_GEOMETRY_QSS_VALUES = {
    f"{prefix}_{token.name.lower()}": f"{token.value}px"
    for prefix, scale in (("spacing", Spacing), ("radius", Radius), ("font", FontSize))
    for token in scale
}


def qss_color(color: QColor) -> str:
    if color.alpha() == 255:
        return color.name(QColor.NameFormat.HexRgb)
    return color.name(QColor.NameFormat.HexArgb)


def render_qss(
    template: str,
    *,
    is_dark: bool | None = None,
    **extra: str | QColor,
) -> str:
    # 用 $token 渲染单份 QSS 模板，避免在 Python f-string 里双写 {{}}
    palette = theme_palette(is_dark)
    values = dict(_GEOMETRY_QSS_VALUES)
    values.update((field.name, qss_color(getattr(palette, field.name))) for field in fields(ThemePalette))
    for key, value in extra.items():
        values[key] = qss_color(value) if isinstance(value, QColor) else value
    return Template(template).substitute(values)


def render_qss_pair(template: str, **extra: str | QColor) -> tuple[str, str]:
    return (
        render_qss(template, is_dark=False, **extra),
        render_qss(template, is_dark=True, **extra),
    )


# qfluentwidgets TextBrowser 默认像输入框（底色、边框、内边距、hover 和 focus 变化），只读长文改成和窗口同色；
# 留白应由 document().setDocumentMargin() 控制以随内容滚动，所以清掉 QSS padding；
# focus 的强调色下划线是代码画的，调用处还要 layer.hide()
FLAT_TEXT_BROWSER_QSS = """
    TextBrowser,
    TextBrowser:hover,
    TextBrowser:focus,
    TextBrowser:focus:hover {
        background-color: $window;
        border: none;
        padding: 0px;
    }
"""
