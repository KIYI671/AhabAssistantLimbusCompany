"""配置类文件的底层读写工具：原子替换写盘与跨进程文件锁。

主桌面与桌面分身是同一安装目录下的两个 AALC 进程，共用 ``config.yaml`` 与
``runtime_state.yaml``。这里的两个工具解决两类问题：

- ``atomic_write_text``：先写同目录临时文件再 ``os.replace``，进程在写盘中途被结束
  （例如分身注销）时，磁盘上要么是旧文件、要么是新文件，不会出现写了一半的文件。
- ``file_lock``：同一时刻只允许一个进程（及进程内一个线程）执行
  「读磁盘 → 合并本次改动 → 写回」，避免两个进程各自基于旧内容整份写回、互相覆盖。

本模块不依赖 Qt，可在 ``module/``、``tasks/`` 与测试中直接使用。
"""

from __future__ import annotations

import os
import sys
import threading
import time
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path

# Windows 上目标文件正被其他进程（杀毒软件、编辑器、另一个 AALC 的读取）打开时，
# os.replace 会短暂抛 PermissionError，重试几次即可。
_REPLACE_RETRIES = 20
_REPLACE_RETRY_INTERVAL = 0.05

_LOCK_POLL_INTERVAL = 0.02
_DEFAULT_LOCK_TIMEOUT = 10.0

# 进程内按锁文件路径区分的线程锁。msvcrt/fcntl 的文件锁按句柄或进程生效，
# 同进程的两个线程需要先在这里排队，否则会在同一进程里互相“抢到”锁。
_thread_locks: dict[str, threading.Lock] = {}
_thread_locks_guard = threading.Lock()


def atomic_write_text(path: str | os.PathLike[str], text: str, encoding: str = "utf-8") -> None:
    """把 text 原子地写入 path：写临时文件并 fsync 后用 os.replace 替换目标文件。"""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f".{target.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    try:
        with open(tmp, "w", encoding=encoding, newline="") as file:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        _replace_with_retry(tmp, target)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def _replace_with_retry(src: Path, dst: Path) -> None:
    for attempt in range(_REPLACE_RETRIES):
        try:
            os.replace(src, dst)
            return
        except PermissionError:
            if attempt == _REPLACE_RETRIES - 1:
                raise
            time.sleep(_REPLACE_RETRY_INTERVAL)


def _thread_lock_for(lock_path: Path) -> threading.Lock:
    key = os.path.normcase(str(lock_path.resolve()))
    with _thread_locks_guard:
        lock = _thread_locks.get(key)
        if lock is None:
            lock = _thread_locks[key] = threading.Lock()
        return lock


@contextmanager
def file_lock(path: str | os.PathLike[str], timeout: float = _DEFAULT_LOCK_TIMEOUT) -> Iterator[None]:
    """对 path 加跨进程互斥锁（锁的是旁边的 ``<name>.lock`` 文件，不是数据文件本身）。

    锁住数据文件本身会让 os.replace 在 Windows 上失败，所以用单独的锁文件。
    超时抛 TimeoutError，调用方据此决定放弃本次写入还是报错。
    """
    data_path = Path(path)
    lock_path = data_path.with_name(f"{data_path.name}.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    thread_lock = _thread_lock_for(lock_path)
    deadline = time.monotonic() + timeout
    if not thread_lock.acquire(timeout=timeout):
        raise TimeoutError(f"等待文件锁超时: {lock_path}")
    try:
        with open(lock_path, "a+b") as handle:
            _acquire_os_lock(handle, lock_path, deadline)
            try:
                yield
            finally:
                _release_os_lock(handle)
    finally:
        thread_lock.release()


if sys.platform == "win32":
    import msvcrt

    def _try_os_lock(handle) -> bool:
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        return True

    def _release_os_lock(handle) -> None:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)

else:
    import fcntl

    def _try_os_lock(handle) -> bool:
        try:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
        return True

    def _release_os_lock(handle) -> None:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


def _acquire_os_lock(handle, lock_path: Path, deadline: float) -> None:
    while not _try_os_lock(handle):
        if time.monotonic() >= deadline:
            raise TimeoutError(f"等待文件锁超时: {lock_path}")
        time.sleep(_LOCK_POLL_INTERVAL)


def file_signature(path: str | os.PathLike[str]) -> tuple[int, int] | None:
    """返回 (mtime_ns, size)，文件不存在时返回 None；用于廉价判断文件是否被别的进程改过。"""
    try:
        stat = os.stat(path)
    except FileNotFoundError:
        return None
    return stat.st_mtime_ns, stat.st_size


def newest_first(files: Iterable[Path]) -> list[Path]:
    """按创建时间从新到旧排序；没有 st_birthtime 的平台（如部分 Linux 文件系统）退回 mtime。"""

    def created_at(file: Path) -> float:
        stat = file.stat()
        return getattr(stat, "st_birthtime", stat.st_mtime)

    return sorted(files, key=created_at, reverse=True)
