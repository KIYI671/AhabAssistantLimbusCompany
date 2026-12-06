from __future__ import annotations

import errno
import os
import tempfile
import threading
from pathlib import Path

if os.name == "nt":
    import msvcrt
else:
    import fcntl

_DEFAULT_LOCK_FILENAME = "aalc_game_control.lock"
_WINDOWS_LOCK_SUBDIR = "AALC"
_CONTENTION_ERRNOS = frozenset(
    code
    for code in (
        errno.EACCES,
        errno.EAGAIN,
        errno.EWOULDBLOCK,
        getattr(errno, "EDEADLK", None),
        getattr(errno, "EDEADLOCK", None),
    )
    if code is not None
)


def default_game_lock_path() -> Path:
    if os.name == "nt":
        # Avoid %TEMP%: RDS PerSessionTempDir redirects %TEMP% to %TEMP%\<SessionId> per session.
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
        base_dir = Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
        return base_dir / _WINDOWS_LOCK_SUBDIR / _DEFAULT_LOCK_FILENAME
    return Path(tempfile.gettempdir()) / _DEFAULT_LOCK_FILENAME


def _try_lock_fd(fd: int) -> bool:
    try:
        if os.name == "nt":
            if os.fstat(fd).st_size == 0:
                os.write(fd, b"0")
            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError as exc:
        if exc.errno in _CONTENTION_ERRNOS:
            return False
        raise


def _unlock_fd(fd: int) -> None:
    if os.name == "nt":
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(fd, fcntl.LOCK_UN)


class GameControlLock:
    """Non-blocking OS file lock preventing concurrent game control across AALC instances."""

    def __init__(self, lock_path: str | Path | None = None) -> None:
        self._lock_path = default_game_lock_path() if lock_path is None else Path(lock_path)
        self._thread_lock = threading.Lock()
        self._fd: int | None = None

    @property
    def lock_path(self) -> Path:
        return self._lock_path

    @property
    def is_held(self) -> bool:
        with self._thread_lock:
            return self._fd is not None

    def try_acquire(self) -> bool:
        """Attempt to acquire the lock without blocking; raise RuntimeError if already held."""
        with self._thread_lock:
            if self._fd is not None:
                raise RuntimeError("GameControlLock is already held by this instance")
            self._lock_path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(self._lock_path, os.O_CREAT | os.O_RDWR)
            try:
                if not _try_lock_fd(fd):
                    os.close(fd)
                    return False
            except Exception:
                os.close(fd)
                raise
            self._fd = fd
            return True

    def release(self) -> None:
        """Release the lock if currently held (idempotent)."""
        with self._thread_lock:
            if self._fd is None:
                return
            fd = self._fd
            self._fd = None
            try:
                _unlock_fd(fd)
            finally:
                os.close(fd)


def acquire_game_control_lock(lock_path: str | Path | None = None) -> GameControlLock | None:
    lock = GameControlLock(lock_path)
    if not lock.try_acquire():
        return None
    return lock
