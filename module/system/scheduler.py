"""
系统计划任务：每日定时启动 AALC、登录后自启动。

`ScheduleHelper` 负责参数检查和日志，具体注册交给 `SchedulerBackend`。
目前只有 Windows 任务计划程序实现；macOS（launchd）或 Linux（systemd timer）
实现同样三个方法，并在 `_platform_backend()` 中按 `utils.os_flags` 返回即可。
"""

import datetime
import getpass
import os
import sys
from typing import Protocol

from module.logger import log
from utils.os_flags import IS_WINDOWS


class SchedulerBackend(Protocol):
    """
    某个系统计划任务服务的注册接口；`cmd_line` 是传给 AALC 可执行文件的参数。
    """

    def register_daily_task(self, task_name: str, cmd_line: str, h: int, m: int) -> None: ...

    def register_onstart_task(self, task_name: str, cmd_line: str) -> None: ...

    def unregister_task(self, task_name: str) -> None: ...


class UnsupportedSchedulerError(RuntimeError):
    """
    当前系统还没有计划任务实现。
    """


def supports_scheduler() -> bool:
    """
    当前系统是否支持注册计划任务。
    """
    return IS_WINDOWS


def _platform_backend() -> SchedulerBackend:
    if IS_WINDOWS:
        return WindowsTaskScheduler()
    raise UnsupportedSchedulerError("当前系统暂不支持计划任务")


class ScheduleHelper:
    """
    计划任务入口；不传 `backend` 时使用当前系统的实现。
    """

    def __init__(self, backend: SchedulerBackend | None = None):
        self._impl = backend if backend is not None else _platform_backend()

    def register_daily_task(self, task_name: str, cmd_line: str, h: int, m: int) -> None:
        """
        注册每天 `h`:`m` 运行的任务，时间无效时抛出 ValueError。
        """
        if (h not in range(24)) or (m not in range(60)):
            raise ValueError("无效参数")
        self._impl.register_daily_task(task_name, cmd_line, h, m)

    def register_onstart_task(self, task_name: str, cmd_line: str) -> None:
        """
        注册用户登录后运行的任务。
        """
        self._impl.register_onstart_task(task_name, cmd_line)

    def unregister_task(self, task_name: str) -> None:
        """
        注销任务 `task_name`。
        """
        self._impl.unregister_task(task_name)
        log.info("移除每日任务成功")


# 任务计划程序 COM 常量
_TRIGGER_DAILY = 2
_TRIGGER_LOGON = 9
_ACTION_EXEC = 0
_RUNLEVEL_HIGHEST = 1
_LOGON_INTERACTIVE_TOKEN = 3
_TASK_CREATE_OR_UPDATE = 6
# 登录自启动早期写在注册表 Run 项里，注销时一并清理旧版本留下的条目。
_LEGACY_AUTOSTART_TASK = "AALC Autostart"


class WindowsTaskScheduler:
    """
    Windows 任务计划程序实现，任务以最高权限在用户登录会话中运行。
    """

    def __init__(self):
        import win32com.client

        self.scheduler = win32com.client.Dispatch("Schedule.Service")
        self.scheduler.Connect()
        self.root = self.scheduler.GetFolder("\\")

    def register_daily_task(self, task_name: str, cmd_line: str, h: int, m: int) -> None:
        task_def = self._new_task_definition(task_name, cmd_line, "AALC Daily Task")
        trigger = task_def.Triggers.Create(_TRIGGER_DAILY)
        trigger.StartBoundary = datetime.datetime.now().replace(hour=h, minute=m, second=0, microsecond=0).isoformat()
        trigger.DaysInterval = 1
        trigger.Enabled = True
        self._register(task_name, task_def)
        log.info(f"创建每日任务成功，执行时间为每日{h:02d}:{m:02d}")

    def register_onstart_task(self, task_name: str, cmd_line: str) -> None:
        task_def = self._new_task_definition(task_name, cmd_line, "AALC OnStart Task")
        trigger = task_def.Triggers.Create(_TRIGGER_LOGON)
        trigger.Enabled = True
        self._register(task_name, task_def)

    def unregister_task(self, task_name: str) -> None:
        from pywintypes import com_error

        try:
            if task_name == _LEGACY_AUTOSTART_TASK:
                self._remove_registry_autostart(task_name)
            self.root.DeleteTask(task_name, 0)
        except com_error as e:
            log.warning(f"尝试删除不存在的任务 {task_name}")
            raise e

    def _new_task_definition(self, task_name: str, cmd_line: str, description: str):
        task_def = self.scheduler.NewTask(0)
        task_def.RegistrationInfo.Description = description
        task_def.RegistrationInfo.Author = getpass.getuser()

        action = task_def.Actions.Create(_ACTION_EXEC)
        action.Path = sys.executable
        action.Arguments = cmd_line
        action.WorkingDirectory = os.path.dirname(sys.executable)

        task_def.Principal.RunLevel = _RUNLEVEL_HIGHEST
        task_def.Principal.LogonType = _LOGON_INTERACTIVE_TOKEN
        task_def.Principal.Id = task_name
        task_def.Settings.Enabled = True
        task_def.Settings.Hidden = False
        task_def.Settings.ExecutionTimeLimit = "PT0S"
        task_def.Settings.DisallowStartIfOnBatteries = False
        task_def.Settings.StopIfGoingOnBatteries = False
        return task_def

    def _register(self, task_name: str, task_def) -> None:
        from pywintypes import com_error

        try:
            self.root.RegisterTaskDefinition(
                task_name, task_def, _TASK_CREATE_OR_UPDATE, None, None, _LOGON_INTERACTIVE_TOKEN
            )
        except com_error as e:
            log.error(f"创建任务 {task_name} 失败")
            raise e

    @staticmethod
    def _remove_registry_autostart(task_name: str) -> None:
        import winreg

        key_path = r"Software\Microsoft\Windows\CurrentVersion\Run"
        try:
            key = winreg.OpenKey(winreg.HKEY_CURRENT_USER, key_path, 0, winreg.KEY_SET_VALUE)
            winreg.DeleteValue(key, task_name)
            winreg.CloseKey(key)
            log.debug(f"已移除启动项: {task_name}")
        except FileNotFoundError:
            pass  # 已经不存在了
        except Exception as e:
            log.debug(f"通过移除注册表移除启动项失败: {e}")
