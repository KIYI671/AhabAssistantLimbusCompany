"""
原生窗口标题栏的深浅色。
"""

import ctypes

from utils.os_flags import IS_WINDOWS

# DWMWA_USE_IMMERSIVE_DARK_MODE：Windows 10 20H1 起为 20，更早的版本为 19。
_DWM_DARK_MODE_ATTRIBUTES = (20, 19)


def set_title_bar_dark(window_id: int, dark: bool) -> None:
    """
    把原生窗口 `window_id` 的标题栏设为深色或浅色；不支持的系统上什么都不做。
    """
    if not IS_WINDOWS:
        return
    try:
        from ctypes import wintypes

        value = ctypes.c_int(1 if dark else 0)
        for attr in _DWM_DARK_MODE_ATTRIBUTES:
            result = ctypes.windll.dwmapi.DwmSetWindowAttribute(
                wintypes.HWND(window_id),
                attr,
                ctypes.byref(value),
                ctypes.sizeof(value),
            )
            if result == 0:
                break
    except Exception:
        pass
