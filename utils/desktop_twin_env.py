# coding: utf-8
"""在程序最早期解析桌面分身参数。

必须早于 module.config 导入，因为 Config 构造时要根据分身环境强制前台输入。
"""
import os
import sys

_SESSION_ARG = "--desktop-twin-session"
_SESSION_ENV = "AALC_DESKTOP_TWIN"


def _parse():
    args = list(sys.argv[1:])
    is_twin = False
    if _SESSION_ARG in args:
        idx = args.index(_SESSION_ARG)
        values = args[idx + 1:idx + 5]
        if len(values) == 4:
            # 校验控制进程仍在、且本进程确实运行在目标子会话中
            try:
                from utils.desktop_twin import SessionContext
                context = SessionContext.from_args(values)
                context.check()
                os.environ[_SESSION_ENV] = " ".join(values)
                is_twin = True
            except Exception:
                pass
        del args[idx:idx + 5]
    if "--data-session" in args:
        idx = args.index("--data-session")
        if not is_twin and idx + 1 < len(args) and args[idx + 1]:
            os.environ[_SESSION_ENV] = args[idx + 1]
            is_twin = True
        del args[idx:idx + 2]
    return is_twin, args


IS_DESKTOP_TWIN, FORWARDED_ARGS = _parse()
sys.argv = [sys.argv[0], *FORWARDED_ARGS]


def in_desktop_twin():
    return IS_DESKTOP_TWIN or bool(os.environ.get(_SESSION_ENV))
