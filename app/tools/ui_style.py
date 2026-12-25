import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QVBoxLayout
from qfluentwidgets import BodyLabel, StrongBodyLabel, isDarkTheme

from app.common.theme import render_qss


class _ToolInstructions(BodyLabel):
    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.size().width() != event.oldSize().width():
            # heightForWidth 会受旧的最小高度限制，窗口变宽时需要先解除限制。
            self.setMinimumHeight(0)
            self.setMinimumHeight(self.heightForWidth(self.width()))


def add_tool_header(layout: QVBoxLayout, paragraphs: list[str] | tuple[str, ...]) -> tuple[BodyLabel, StrongBodyLabel]:
    instructions = _ToolInstructions("\n\n".join(filter(None, paragraphs)))
    instructions.setTextFormat(Qt.PlainText)
    instructions.setWordWrap(True)
    layout.addWidget(instructions)

    status = StrongBodyLabel("状态：初始化中...")
    status.setObjectName("toolStatus")
    layout.addWidget(status)
    return instructions, status


def apply_tool_window_theme(widget, widget_selector: str) -> None:
    """小工具是普通顶层 QWidget，qfluentwidgets 不给它铺底色，深色主题下需要自己画窗口底色和系统标题栏"""
    qss = """
        $selector { background-color: $window; }
        #toolStatus {
            background-color: $surface_subtle;
            border: 1px solid $border;
            border-radius: $radius_control;
            padding: $spacing_xs $spacing_s;
        }
    """
    widget.setStyleSheet(render_qss(qss, selector=widget_selector))
    if os.name == "nt":
        _set_windows_title_bar_theme(widget, dark=isDarkTheme())


def _set_windows_title_bar_theme(widget, dark: bool) -> None:
    try:
        import ctypes
        from ctypes import wintypes

        hwnd = int(widget.winId())
        value = ctypes.c_int(1 if dark else 0)
        for attr in (20, 19):
            result = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                wintypes.HWND(hwnd),
                attr,
                ctypes.byref(value),
                ctypes.sizeof(value),
            )
            if result == 0:
                break
    except Exception:
        pass
