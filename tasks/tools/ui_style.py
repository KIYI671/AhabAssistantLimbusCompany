import os

from qfluentwidgets import isDarkTheme

from app.common.theme import render_qss


def apply_tool_window_theme(widget, widget_selector: str) -> None:
    """小工具是普通顶层 QWidget，qfluentwidgets 不给它铺底色，深色主题下需要自己画窗口底色和系统标题栏"""
    widget.setStyleSheet(render_qss("$selector { background-color: $window; }", selector=widget_selector))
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
