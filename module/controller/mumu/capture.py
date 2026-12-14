"""
MuMu 截图：nemu IPC 截图放在单线程执行器里跑，超时不取消，下一次截图接着等同一个调用。
"""

import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor

import numpy as np

from module.logger import log

from .nemu_ipc import NemuIpc

# 截图在途超过该时长视为卡死（正常截图远小于此值），届时弃用旧调用链并换新重试
STUCK_DEADLINE_SECONDS = 10.0


def _new_executor() -> ThreadPoolExecutor:
    return ThreadPoolExecutor(max_workers=1, thread_name_prefix="AALC-MuMuCapture")


class NemuScreenCapture:
    def __init__(self, ipc: NemuIpc) -> None:
        self._ipc = ipc
        self._executor = _new_executor()
        self._state_lock = threading.Lock()
        self._pending: Future[np.ndarray] | None = None
        self._pending_since = 0.0

    def _swap_if_stuck(self) -> None:
        """
        在途截图超过卡死阈值时换掉执行器和 IPC 锁，让后续调用立即重新尝试。

        必须先于 connect()/read_resolution() 调用，否则这些调用会堵在卡死线程持有的旧锁上，永远到不了这里。
        卡死的旧线程会永久泄漏并持有旧锁；进程退出时 concurrent.futures 会对工作线程无超时 join，
        若 DLL 调用持续不返回，只能杀掉 MuMu 进程使其返回。
        """
        with self._state_lock:
            if self._pending is None or time.monotonic() - self._pending_since <= STUCK_DEADLINE_SECONDS:
                return
            self._executor = _new_executor()
            self._ipc.lock = threading.RLock()
            self._pending = None
            log.warning("MuMu截图疑似卡死，已更换执行器与IPC锁，后续截图将重新尝试")

    def _forget(self, future: Future[np.ndarray]) -> None:
        with self._state_lock:
            if self._pending is future:
                self._pending = None

    def screenshot(self, timeout: float = 0.5) -> np.ndarray:
        """
        Returns:
            np.ndarray: Image array in RGB color space, already flipped upright
        """
        self._swap_if_stuck()

        ipc = self._ipc
        if ipc.connect_id == 0:
            ipc.connect()
        if ipc.height == 0:
            ipc.read_resolution()

        with self._state_lock:
            future = self._pending
            if future is None:
                future = self._executor.submit(ipc.capture_display)
                self._pending = future
                self._pending_since = time.monotonic()

        timeout = max(0.0, float(timeout))
        try:
            image, size_changed = future.result(timeout=timeout)
        except TimeoutError as exc:
            # 不取消：运行中的 ctypes 调用无法安全终止。下一轮继续等待并复用其有效结果。
            raise TimeoutError(f"MuMu截图超过 {timeout:.2f}s，等待同一个 IPC 调用完成") from exc
        except Exception:
            self._forget(future)
            raise
        with self._state_lock:
            if self._pending is not future:
                return image
            self._pending = None
            if not size_changed:
                return image
            # 重截成功后再更新缓存，失败时下一帧仍能检测到尺寸变化。
            ipc.height, ipc.width = image.shape[:2]
        ipc.sync_win_size()
        return image
