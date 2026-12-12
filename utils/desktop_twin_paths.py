# coding: utf-8
# 来源：March7thAssistant (https://github.com/moesnow/March7thAssistant)
# 原作者 moesnow 及贡献者，采用 GNU GPL-3.0 许可证。
# 本文件由该项目 utils.paths 移植并适配 AALC（原类比：约 25%），保留原版权声明。
# 依据 GPL-3.0 第 13 条与 AALC 的 AGPL-3.0 组合，衍生作品沿用 GPL-3.0 授权。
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


# 分身桌面分辨率设置：存在 config.yaml 的 desktop_twin_resolution 键，改后下次启动分身生效。
# 这个值只在主桌面的分身对话框写、主桌面建会话时读，分身不会改它，不触碰共享配置的防污染规则。
_RESOLUTION_KEY = "desktop_twin_resolution"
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


def _migrate_legacy_file():
    """把旧版独立 txt 的值迁进 config，并把 txt 改名备份（只迁一次）。"""
    from module.logger import log

    try:
        with open(_RESOLUTION_FILE, encoding="utf-8") as f:
            value = f.read().strip()
    except OSError:
        return
    if value not in _RESOLUTION_OPTIONS:
        return
    try:
        from module.config import cfg

        cfg.set_value(_RESOLUTION_KEY, value)
        os.replace(_RESOLUTION_FILE, _RESOLUTION_FILE + ".bak")
        log.info(f"分身分辨率已从旧配置文件迁移到 config.yaml: {value}")
    except Exception as exc:
        log.warning(f"分身分辨率迁移失败，暂用旧配置文件: {exc}")


def current_resolution():
    """返回当前配置的分身桌面分辨率字符串。"""
    _migrate_legacy_file()
    from module.config import cfg

    value = cfg.get_value(_RESOLUTION_KEY, DEFAULT_RESOLUTION)
    if value in _RESOLUTION_OPTIONS:
        return value
    return DEFAULT_RESOLUTION


def set_resolution(value):
    if value not in _RESOLUTION_OPTIONS:
        raise ValueError(f"未知的分辨率: {value}")
    from module.config import cfg

    cfg.set_value(_RESOLUTION_KEY, value)


def desktop_size():
    """返回当前配置的 (宽, 高)，供 RDP 控件使用。"""
    return _RESOLUTION_OPTIONS[current_resolution()]
