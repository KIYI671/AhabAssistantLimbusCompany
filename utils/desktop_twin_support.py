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
from pathlib import Path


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
    path = Path(path)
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

def cleanup_stale_launcher_tasks():
    """删除上次崩溃残留的 AALC-DesktopTwin-* 计划任务。

    任务是按 UUID 命名的一次性启动器，正常流程在 ScheduledLauncher.remove_registration
    里删掉；进程崩溃时会留下最高权限的空任务。只在打开分身窗口时清理，
    且只删 AALC 自己的、当前未运行的任务。
    """
    if os.name != "nt":
        return 0
    try:
        import win32com.client

        service = win32com.client.Dispatch("Schedule.Service")
        service.Connect()
        root = service.GetFolder("\\")
        removed = 0
        for task in root.GetTasks(0):
            name = getattr(task, "Name", "") or ""
            if not name.startswith("AALC-DesktopTwin-"):
                continue
            try:
                if task.State == 4:  # TASK_STATE_RUNNING
                    continue
                root.DeleteTask(name, 0)
                removed += 1
            except Exception:
                continue
        return removed
    except Exception as error:
        # 计划服务不可用（精简版 Windows / 权限不足）不该挡住分身窗口。
        from module.logger import log

        log.warning(f"桌面分身：清理残留计划任务失败：{error}")
        return 0

