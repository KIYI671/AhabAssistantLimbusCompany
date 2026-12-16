from __future__ import annotations

from threading import Event

from PySide6.QtCore import QT_TRANSLATE_NOOP, QMutex, QThread

from app import mediator
from app.windows_toast import TemplateToast, send_toast
from module.automation import auto
from module.config import cfg
from module.logger import log
from module.my_error.my_error import (
    backMainWinError,
    cannotOperateGameError,
    netWorkUnstableError,
    notWaitError,
    unableToFindTeamError,
    unexpectNumError,
    userStopError,
    withOutAdminError,
    withOutGameWinError,
    withOutPicError,
)
from module.system_actions import apply_power_keep_awake
from tasks.base.retry_monitor import retry_monitor
from tasks.base.run_plan import RunPlan
from tasks.base.script_task_scheme import script_task
from tasks.base.task_hooks import TaskHooks


def _on_hdr_warning(acknowledged: Event) -> None:
    mediator.hdr_warning.emit(acknowledged)


def _on_mirror_progress(finished: int, remaining: int, hard: bool) -> None:
    mediator.mirror_signal.emit(finished, remaining, hard)


def _on_mirror_finished() -> None:
    mediator.mirror_bar_kill_signal.emit()


def _on_task_started(task_id: str) -> None:
    mediator.task_item_started.emit(task_id)


def _on_task_completed(run_time: str) -> None:
    QT_TRANSLATE_NOOP("WindowsToast", "AALC 运行结束")
    QT_TRANSLATE_NOOP("WindowsToast", "所有任务已完成")
    send_toast(
        "AALC 运行结束",
        ["所有任务已完成", run_time],
        template=TemplateToast.NormalTemplate,
    )


def _on_enkephalin_stall(message: str) -> None:
    mediator.link_start.emit()
    mediator.warning.emit(message)


def create_ui_task_hooks() -> TaskHooks:
    """构建将无头任务事件转发至主窗口与系统通知的回调集合。"""
    return TaskHooks(
        on_hdr_warning=_on_hdr_warning,
        on_mirror_progress=_on_mirror_progress,
        on_mirror_finished=_on_mirror_finished,
        on_task_started=_on_task_started,
        on_task_completed=_on_task_completed,
        on_enkephalin_stall=_on_enkephalin_stall,
    )


class my_script_task(QThread):
    def __init__(self, plan: RunPlan, hooks: TaskHooks | None = None):
        super().__init__()
        self.mutex = QMutex()
        self.plan = plan
        self._hooks = hooks or create_ui_task_hooks()

    def run(self):
        self.mutex.lock()

        try:
            self._run()
        except (
            ConnectionError,
            userStopError,
            unableToFindTeamError,
            unexpectNumError,
            cannotOperateGameError,
            netWorkUnstableError,
            backMainWinError,
            withOutGameWinError,
            notWaitError,
            withOutPicError,
            withOutAdminError,
        ) as e:
            self.exception = e
        except Exception as e:
            self.exception = e
            log.exception("脚本线程执行失败")
        finally:
            retry_monitor.stop()
            self.mutex.unlock()

    def terminate(self):
        retry_monitor.stop()
        super().terminate()
        # TerminateThread 不会释放被杀线程持有的 RLock,换新锁防止后续任务取锁永久阻塞
        auto.reset_safety_locks()

    def _run(self):
        keep_awake_enabled = bool(cfg.get_value("experimental_keep_screen_awake", False))
        try:
            if keep_awake_enabled:
                apply_power_keep_awake(True)
            ret = script_task(self.plan, hooks=self._hooks)
            if ret == 0:
                mediator.kill_signal.emit()
        finally:
            if keep_awake_enabled:
                # 先切回 AALC 再释放线程级防息屏，避免游戏仍持有前台时继续阻止息屏。
                mediator.request_focus.emit()
                self.msleep(800)  # 覆盖 WinRT toast 异步归还焦点（延迟约 600ms），再释放防息屏
                apply_power_keep_awake(False)
            auto.clear_img_cache()
