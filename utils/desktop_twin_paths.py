# coding: utf-8
"""桌面分身子进程所需的路径/参数辅助。

对应三月七 utils.paths 中被 desktop_twin.py 使用的少量函数。
"""
import os
import sys


def launcher_path():
    """图形界面入口：打包后是 exe，源码运行是 main.py。"""
    if getattr(sys, "frozen", False):
        return os.path.abspath(sys.executable)
    return os.path.abspath(os.path.join(os.path.dirname(os.path.dirname(__file__)), "main.py"))


def child_arguments():
    """把分身环境标记透传给子进程（计划任务可能重置环境变量）。"""
    from utils.desktop_twin import SESSION_ENV
    value = os.getenv(SESSION_ENV)
    return ["--data-session", value] if value else []


MAIN_PORT = 62333
TWIN_PORT = 62334


def twin_port():
    """分身实例的单实例通信端口。

    主桌面用 62333，分身必须用不同端口，否则同机回环下两个会话的进程
    会互相把参数转发给对方，导致分身 AALC 起不来。
    """
    return TWIN_PORT


def current_port():
    from utils.desktop_twin import in_desktop_twin
    return TWIN_PORT if in_desktop_twin() else MAIN_PORT


# 分身桌面分辨率设置：独立于 config.yaml，改后下次启动分身生效
_RESOLUTION_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                "desktop_twin_resolution.txt")
_RESOLUTION_OPTIONS = {
    "1280*720": (1280, 720),
    "1920*1080": (1920, 1080),
    "2560*1440": (2560, 1440),
    "3840*2160": (3840, 2160),
}
DEFAULT_RESOLUTION = "2560*1440"


def resolution_options():
    return dict(_RESOLUTION_OPTIONS)


def current_resolution():
    """返回当前配置的分身桌面分辨率字符串。"""
    try:
        with open(_RESOLUTION_FILE, encoding="utf-8") as f:
            value = f.read().strip()
        if value in _RESOLUTION_OPTIONS:
            return value
    except OSError:
        pass
    return DEFAULT_RESOLUTION


def set_resolution(value):
    if value not in _RESOLUTION_OPTIONS:
        raise ValueError(f"未知的分辨率: {value}")
    with open(_RESOLUTION_FILE, "w", encoding="utf-8") as f:
        f.write(value)


def desktop_size():
    """返回当前配置的 (宽, 高)，供 RDP 控件使用。"""
    return _RESOLUTION_OPTIONS[current_resolution()]
