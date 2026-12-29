"""UI 层的游戏控制锁与后台线程生命周期管理。

核心分工（把「锁和线程何时释放」与「UI 窗口何时销毁」解耦）：
- GameLockRunner：挂在页面/工具窗口上，对外提供 acquire() / stop() / is_running()。
- _LockTicket：acquire() 上下文返回的凭证；只有成功调 ticket.start() 才会把锁转交给当次运行，
  在启动前提前 return 或抛异常时由 acquire() 自动放锁。
- _RunGuard：不挂任何窗口 parent 的 UI 线程 QObject，专门强持有当次的 (worker, lease, cleanup)。
  即使 WA_DeleteOnClose 工具窗口已经销毁，它也继续活在 _LIVE_RUNS 里，直到线程真正退出、
  在锁内跑完清理后再释放文件锁。
- _FinishRelay：挂在 GameLockRunner 下的短命转发器。窗口销毁时 Qt 自动断开它（不再回调已销毁控件），
  同时比对 worker 身份，过滤掉「停后立即重启」时旧线程晚到的 finished 信号。
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from PySide6.QtCore import QObject, Qt
from qfluentwidgets import InfoBar, InfoBarPosition

from module.config import cfg
from module.logger import log
from module.system.game_control_lock import (
    GameControlLock,
    acquire_game_control_lock_for_config,
)

# 模块级强引用集合：PySide6 6.9.2 的信号连接不会保活 Python 接收对象，
# 工具窗口关闭（WA_DeleteOnClose）后也必须靠它保活 _RunGuard，直到线程退出释放文件锁。
_LIVE_RUNS: set[_RunGuard] = set()


def _safe_disconnect(signal: Any, slot: Callable[..., Any]) -> None:
    disconnect = getattr(signal, "disconnect", None)
    if disconnect is None:
        return
    try:
        disconnect(slot)
    except (RuntimeError, TypeError):
        pass


def _is_worker_running(worker: Any) -> bool:
    try:
        return bool(worker.isRunning())
    except RuntimeError:
        # 底层 C++ QThread 已被销毁时视作未运行，避免跳过释锁流程。
        return False


class _RunGuard(QObject):
    """单次运行的锁与清理托管对象（独立于窗口生命周期，运行在 UI 线程）。

    因为 parent=None 且在 UI 线程创建：
    1. 窗口销毁不会连带删掉它，避免线程停止超时时提前丢锁或丢失清理。
    2. QThread.finished 跨线程触发时，Qt AutoConnection 会排队到 UI 线程执行 on_worker_finished，
       与 UI 线程上的 stop() 天然串行，无需额外线程锁。
    """

    def __init__(self, worker: Any, lease: GameControlLock) -> None:
        super().__init__(None)
        self.worker = worker
        self.lease = lease
        # 状态位说明：
        # - _stopping：stop() 正在同步等待线程结束，期间忽略 on_worker_finished，由 stop() 统一清理并释锁。
        # - _timed_out：stop() 等待超时但线程仍在跑，此时放行后续晚到的 on_worker_finished 来补跑 cleanup 并释锁。
        # - _finalized：已执行过释放流程，确保 cleanup 和 lease.release() 至多执行一次。
        self._stopping = False
        self._timed_out = False
        self._finalized = False
        self._cleanup: Callable[[], None] | None = None

    @property
    def finalized(self) -> bool:
        return self._finalized

    def mark_stopping(self, cleanup: Callable[[], None] | None) -> None:
        self._stopping = True
        self._timed_out = False
        # 若上一次超时 stop() 已登记 cleanup，而二次 stop() 未传 cleanup，则沿用旧登记避免漏清理。
        if cleanup is not None:
            self._cleanup = cleanup

    def mark_timed_out(self) -> None:
        self._timed_out = True

    def on_worker_finished(self) -> None:
        if self._finalized:
            return
        # stop() 正在同步等线程退出，交回给 stop() 的 finally 统一先清理再释锁。
        if self._stopping and not self._timed_out:
            return
        if _is_worker_running(self.worker):
            return
        # 自然结束（_timed_out=False）不跑停止清理；超时后晚退（_timed_out=True）补跑已登记的清理。
        self.finalize(run_cleanup=self._timed_out)

    def finalize(self, *, run_cleanup: bool = False) -> None:
        if self._finalized:
            return
        self._finalized = True
        try:
            # 必须在释锁前完成清理（恢复游戏窗口、清截图缓存等），防止其他实例提前抢锁冲突。
            if run_cleanup and self._cleanup is not None:
                try:
                    self._cleanup()
                except Exception as exc:
                    log.error(f"任务停止清理失败: {exc}")
        finally:
            try:
                self.lease.release()
            finally:
                _LIVE_RUNS.discard(self)
                self.deleteLater()

    def abort(self) -> None:
        # 线程启动失败时调用：不释锁（由 acquire() 的 finally 负责），仅撤掉 guard 自身。
        self._finalized = True
        _LIVE_RUNS.discard(self)
        self.deleteLater()


class _FinishRelay(QObject):
    """挂在 GameLockRunner 下的 UI 结束转发器，负责断连已销毁窗口并过滤旧线程信号。"""

    def __init__(
        self,
        runner: GameLockRunner,
        worker: Any,
        guard: _RunGuard,
        on_finished: Callable[[], None] | None,
    ) -> None:
        super().__init__(runner)
        self._runner = runner
        self._worker = worker
        self._guard = guard
        self._on_finished = on_finished

    def deliver(self) -> None:
        self.deleteLater()
        # 快速停后重启时，runner._worker 已换成新线程，直接丢弃旧线程晚到的 finished 避免误重置 UI。
        if self._runner._worker is not self._worker:
            return
        self._runner._worker = None
        if self._runner._active_run is self._guard:
            self._runner._active_run = None
        if self._on_finished is not None:
            self._on_finished()


class _LockTicket:
    """acquire() 产出的单次启动凭证，用来把已拿到的锁租约转交给 worker。"""

    def __init__(self, runner: GameLockRunner, lease: GameControlLock) -> None:
        self._runner = runner
        self._lease = lease
        self.committed = False

    def start(self, worker: Any, *, on_finished: Callable[[], None] | None = None) -> None:
        if self.committed:
            raise RuntimeError("Lock ticket has already been started")
        self._runner._start_with_lease(worker, self._lease, on_finished=on_finished)
        self.committed = True


class GameLockRunner(QObject):
    """管理单个 UI 入口的「先拿锁 -> 启线程 -> 停线程并清理 -> 放锁」完整生命周期。"""

    def __init__(
        self,
        anchor: QObject | None,
        *,
        lock_path: str | Path | Sequence[str | Path] | None = None,
    ) -> None:
        super().__init__(anchor if isinstance(anchor, QObject) else None)
        self._anchor = anchor
        self.lock_path = lock_path
        self._worker: Any = None
        self._active_run: _RunGuard | None = None

    @property
    def worker(self) -> Any:
        return self._worker

    @property
    def active_lease(self) -> GameControlLock | None:
        if self._active_run is None or self._active_run.finalized:
            return None
        return self._active_run.lease

    def is_running(self) -> bool:
        return self._worker is not None and _is_worker_running(self._worker)

    def _warn(
        self,
        title: str,
        content: str,
        on_denied: Callable[[str], None] | None,
    ) -> None:
        if on_denied is not None:
            on_denied(content)
        parent = self._anchor.window() if self._anchor is not None and hasattr(self._anchor, "window") else None
        InfoBar.warning(
            title=title,
            content=content,
            orient=Qt.Orientation.Horizontal,
            isClosable=True,
            duration=4000,
            position=InfoBarPosition.TOP_RIGHT,
            parent=parent,
        )

    def _acquire_lease_or_warn(
        self,
        title: str,
        on_denied: Callable[[str], None] | None,
    ) -> GameControlLock | None:
        if self.is_running():
            reason = self.tr("已有任务正在操作游戏，请等待其结束后再试")
            log.warning(f"{title}：{reason}")
            self._warn(title, reason, on_denied)
            return None
        try:
            lease = acquire_game_control_lock_for_config(cfg, lock_path=self.lock_path)
        except OSError as exc:
            log.error(f"{title}，访问锁文件失败: {exc}")
            reason = self.tr("无法访问运行锁文件，请检查本地应用数据目录权限")
            self._warn(title, reason, on_denied)
            return None
        if lease is None:
            reason = self.tr("已有任务正在操作游戏，请等待其结束后再试")
            log.warning(f"{title}：{reason}")
            self._warn(title, reason, on_denied)
            return None
        return lease

    @contextmanager
    def acquire(
        self,
        *,
        title: str,
        on_denied: Callable[[str], None] | None = None,
    ) -> Iterator[_LockTicket | None]:
        """获取游戏控制锁并返回启动凭证；拿不到锁时弹提示并 yield None。

        调用方可在 with 块内做配置校验或创建 worker；只要未成功调 ticket.start()
        （包括校验不通过提前 return 或抛异常），离开 with 时都会自动释放锁。
        """
        lease = self._acquire_lease_or_warn(title, on_denied)
        if lease is None:
            yield None
            return
        ticket = _LockTicket(self, lease)
        try:
            yield ticket
        finally:
            if not ticket.committed:
                lease.release()

    def _start_with_lease(
        self,
        worker: Any,
        lease: GameControlLock,
        *,
        on_finished: Callable[[], None] | None = None,
    ) -> None:
        guard = _RunGuard(worker, lease)
        relay = _FinishRelay(self, worker, guard, on_finished)
        # 先连 guard 再连 relay：自然退出时先释锁再触发 UI 的 on_finished。
        worker.finished.connect(guard.on_worker_finished)
        worker.finished.connect(relay.deliver)
        _LIVE_RUNS.add(guard)
        self._worker = worker
        self._active_run = guard
        try:
            worker.start()
            # Windows 上 Qt 6.9.2 创建系统线程失败时 QThread.start() 会静默返回且永不发 finished，
            # 此时 isRunning() 与 isFinished() 同时为 False，必须主动报错回滚租约。
            if hasattr(worker, "isFinished") and not _is_worker_running(worker) and not worker.isFinished():
                raise RuntimeError("工作线程启动失败")
        except Exception:
            self._worker = None
            self._active_run = None
            _safe_disconnect(worker.finished, guard.on_worker_finished)
            _safe_disconnect(worker.finished, relay.deliver)
            guard.abort()
            relay.deleteLater()
            raise

    def stop(
        self,
        *,
        request_stop: Callable[[], None] | None = None,
        grace_ms: int = 1000,
        terminate_ms: int = 1000,
        on_terminated: Callable[[], None] | None = None,
        cleanup: Callable[[], None] | None = None,
    ) -> bool:
        """停止当前运行的线程，并在锁内执行 cleanup 后释锁；若线程超时未退出则保留锁并返回 False。"""
        run = self._active_run
        if run is None:
            return True
        worker = run.worker
        run.mark_stopping(cleanup)
        try:
            if _is_worker_running(worker):
                if request_stop is not None:
                    try:
                        request_stop()
                    except Exception as exc:
                        log.error(f"请求停止任务失败: {exc}")
                    worker.wait(grace_ms)
                if _is_worker_running(worker):
                    log.debug("正在终止任务线程...")
                    worker.terminate()
                    worker.wait(terminate_ms)
                    if on_terminated is not None:
                        try:
                            on_terminated()
                        except Exception as exc:
                            log.error(f"终止任务回调失败: {exc}")
        finally:
            # 无论上方是否抛异常，都要明确结束 _stopping 状态：
            # 线程还活着就记超时留给晚到的 finished 补清理释锁；已停则立刻在锁内清理并释锁。
            if _is_worker_running(worker):
                run.mark_timed_out()
            else:
                run.finalize(run_cleanup=True)
        return run.finalized
