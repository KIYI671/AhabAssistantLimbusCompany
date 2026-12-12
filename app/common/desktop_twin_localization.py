# coding: utf-8
"""轻量翻译接口，供桌面分身模块使用。

AALC 的翻译后端是 Qt 的 QTranslator（.ts/.qm），而三月七桌面分身代码
原本走 gettext 的 ``from module.localization import tr``。这里提供同名
的 tr()/tn()，内部转成 QCoreApplication.translate()，让移植过来的代码
无需改动调用点即可接入 AALC 现有的语言切换机制。

放在 app/common/ 而不是 module/：本文件依赖 PySide6，module/ 保持无 Qt 依赖，
Qt 相关代码统一放进 app/ 层。翻译上下文仍是 DesktopTwin，msgid 沿用中文原文。
"""
from PySide6.QtCore import QCoreApplication


def tr(text: str, disambiguation: str | None = None) -> str:
    return QCoreApplication.translate("DesktopTwin", text, disambiguation)


def tn(singular: str, plural: str, n: int) -> str:
    return QCoreApplication.translate("DesktopTwin", singular, None, n)
