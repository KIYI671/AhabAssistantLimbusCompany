# coding: utf-8
# 来源：March7thAssistant (https://github.com/moesnow/March7thAssistant)
# 原作者 moesnow 及贡献者，采用 GNU GPL-3.0 许可证。
# 本文件由该项目移植并适配 AALC（原类比：约 30%，从多个模块抽取少量函数精简重写），保留原版权声明。
# 依据 GPL-3.0 第 13 条与 AALC 的 AGPL-3.0 组合，衍生作品沿用 GPL-3.0 授权。
"""桌面分身模块的公共辅助函数。

把三月七的 utils.admin / utils.runs / utils.schedule / utils.data_files
中桌面分身用到的少量函数集中到这里，避免为了几个函数新增一堆文件。
"""
import json
import os
import tempfile


def process_create_time(pid):
    import psutil
    try:
        return psutil.Process(pid).create_time()
    except Exception:
        return None


def current_user_sid():
    import win32api
    import win32con
    import win32security

    token = win32security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
    try:
        sid = win32security.GetTokenInformation(token, win32security.TokenUser)[0]
    finally:
        token.Close()
    return win32security.ConvertSidToStringSid(sid)


def is_user_admin():
    import ctypes
    return ctypes.windll.shell32.IsUserAnAdmin() != 0


def atomic_json(path, data):
    """原子写 JSON（QLockFile 由调用方持有）。"""
    path = __import__("pathlib").Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def apply_task_settings(task_def):
    """写全任务设置，避免计划程序默认值杀掉长驻 GUI。"""
    settings = task_def.Settings
    settings.ExecutionTimeLimit = "PT0S"
    settings.DisallowStartIfOnBatteries = False
    settings.StopIfGoingOnBatteries = False
    settings.Priority = 4
    settings.AllowHardTerminate = True
