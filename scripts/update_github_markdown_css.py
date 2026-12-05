"""用 github-markdown-css 的 GitHub 配色生成帮助页的 Markdown 样式。

版本记在生成的 CSS 第一行。不带参数按这个版本重新生成，加 --latest 改用 npm 上的最新版。
"""

import argparse
import json
import re
import sys
import urllib.request
from pathlib import Path
from string import Template

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtGui import QColor  # noqa: E402

from app.common.theme import theme_palette  # noqa: E402

LATEST_URL = "https://registry.npmjs.org/github-markdown-css/latest"
URL ="https://unpkg.com/github-markdown-css@{version}/github-markdown-{theme}.css"
TEMPLATE = ROOT / "scripts" / "github_markdown.template.css"
OUTPUT = ROOT / "assets" / "styles" / "github-markdown-{theme}.css"

# 模板里的 $角色 -> 上游 CSS 里取颜色的 (选择器, 属性)
ROLES = {
    "fg": (".markdown-body", "color"),
    "muted": (".markdown-body blockquote", "color"),
    "link": (".markdown-body a", "color"),
    "border": (".markdown-body table td", "border"),
    "border_muted": (".markdown-body h1", "border-bottom"),
    "hr": (".markdown-body hr", "background-color"),
    "mark_bg": (".markdown-body mark", "background-color"),
    "kbd_bg": (".markdown-body kbd", "background-color"),
    "code_bg": (".markdown-body code", "background-color"),
    "pre_bg": (".markdown-body pre", "background-color"),
    "alert_note": (".markdown-body .markdown-alert.markdown-alert-note", "border-left-color"),
    "alert_important": (".markdown-body .markdown-alert.markdown-alert-important", "border-left-color"),
    "alert_warning": (".markdown-body .markdown-alert.markdown-alert-warning", "border-left-color"),
    "alert_tip": (".markdown-body .markdown-alert.markdown-alert-tip", "border-left-color"),
    "alert_caution": (".markdown-body .markdown-alert.markdown-alert-caution", "border-left-color"),
}
_HEADER_VERSION = re.compile(r"github-markdown-css (\S+) \(MIT")
_COLOR = re.compile(r"#[0-9a-fA-F]{3,8}\b|rgba?\([^)]*\)")


def parse_rules(css: str) -> dict[tuple[str, str], str]:
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    declarations = {}
    for selectors, body in re.findall(r"([^{}@]+)\{([^{}]*)\}", css):
        for selector in selectors.split(","):
            selector = " ".join(selector.split())
            for prop, value in re.findall(r"([\w-]+)\s*:\s*([^;]+)", body):
                declarations[(selector, prop.strip())] = value.strip()
    return declarations


def to_qcolor(text: str) -> QColor:
    if text.startswith("rgb"):
        parts = [float(p) for p in text[text.index("(") + 1 : -1].split(",")]
        alpha = parts[3] if len(parts) == 4 else 1.0
        return QColor.fromRgbF(parts[0] / 255, parts[1] / 255, parts[2] / 255, alpha)
    digits = text[1:]
    if len(digits) in (3, 4):
        digits = "".join(c * 2 for c in digits)
    color = QColor("#" + digits[:6])
    if len(digits) == 8:
        color.setAlpha(int(digits[6:], 16))
    return color


def flatten(color: QColor, background: QColor) -> str:
    alpha = color.alphaF()
    mixed = [c * alpha + b * (1 - alpha) for c, b in zip(color.getRgbF()[:3], background.getRgbF()[:3])]
    return QColor.fromRgbF(*mixed).name()


def role_colors(css: str, page_bg: QColor) -> dict[str, str]:
    declarations = parse_rules(css)
    colors = {"page_bg": page_bg.name()}
    for role, key in ROLES.items():
        match = _COLOR.search(declarations[key])
        if match is None:
            raise ValueError(f"{role}: {key} 里没有颜色：{declarations[key]}")
        # 上游有半透明色，这里先按帮助页底色混成不透明色
        colors[role] = flatten(to_qcolor(match.group(0)), page_bg)
    return colors


def output_path(theme: str) -> Path:
    return Path(str(OUTPUT).format(theme=theme))


def current_version() -> str:
    header = output_path("light").read_text(encoding="utf-8").partition("\n")[0]
    match = _HEADER_VERSION.search(header)
    if match is None:
        raise ValueError(f"{output_path('light')} 第一行没有版本号：{header}")
    return match.group(1)


def latest_version() -> str:
    with urllib.request.urlopen(LATEST_URL, timeout=30) as response:
        return json.load(response)["version"]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--latest", action="store_true", help="改用 npm 上 github-markdown-css 的最新版")
    version = latest_version() if parser.parse_args().latest else current_version()
    template = Template(TEMPLATE.read_text(encoding="utf-8"))
    for theme, is_dark in (("light", False), ("dark", True)):
        with urllib.request.urlopen(URL.format(version=version, theme=theme), timeout=30) as response:
            upstream = response.read().decode("utf-8")
        colors = role_colors(upstream, theme_palette(is_dark).window)
        header = (
            f"/* {theme}：scripts/update_github_markdown_css.py 用 github-markdown-css {version}"
            " (MIT, sindresorhus) 的配色生成，改样式请改 scripts/github_markdown.template.css */\n"
        )
        path = output_path(theme)
        path.write_bytes((header + template.substitute(colors)).encode("utf-8"))
        sys.stdout.write(f"{path.relative_to(ROOT)}: {colors}\n")


if __name__ == "__main__":
    main()
