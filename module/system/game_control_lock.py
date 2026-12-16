from __future__ import annotations

import errno
import hashlib
import os
import re
import tempfile
import threading
from pathlib import Path

from utils.adb_endpoint import build_adb_endpoint, normalize_adb_host

if os.name == "nt":
    import msvcrt
else:
    import fcntl

_DEFAULT_LOCK_FILENAME = "aalc_game_control.lock"
_EMULATOR_LOCK_PREFIX = "aalc_game_control_emu_"
_WINDOWS_LOCK_SUBDIR = "AALC"
_MUMU_SIMULATOR_TYPE = 0
_BLUESTACKS_SIMULATOR_TYPE = 1
_MUMU_BASE_ADB_PORT = 16384
_MUMU_PORT_STEP = 32
_LOCAL_ADB_HOSTS = frozenset({"127.0.0.1", "::1", "localhost"})
_UNSAFE_SERIAL_CHARS = re.compile(r"[^a-z0-9.-]+")
_MULTI_DOTS = re.compile(r"\.{2,}")
_MULTI_UNDERSCORES = re.compile(r"_{2,}")
_MAX_SERIAL_PREFIX_LEN = 48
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


def _default_game_lock_dir() -> Path:
    if os.name == "nt":
        # Avoid %TEMP%: RDS PerSessionTempDir redirects %TEMP% to %TEMP%\<SessionId> per session.
        local_app_data = os.environ.get("LOCALAPPDATA", "").strip()
        base_dir = Path(local_app_data) if local_app_data else Path.home() / "AppData" / "Local"
        return base_dir / _WINDOWS_LOCK_SUBDIR
    return Path(tempfile.gettempdir())


def default_game_lock_path() -> Path:
    return _default_game_lock_dir() / _DEFAULT_LOCK_FILENAME


def sanitize_lock_serial(serial: str) -> str:
    normalized = str(serial).strip().lower()
    if not normalized:
        return "default"
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:8]
    cleaned = _UNSAFE_SERIAL_CHARS.sub("_", normalized)
    cleaned = _MULTI_DOTS.sub("_", cleaned)
    cleaned = _MULTI_UNDERSCORES.sub("_", cleaned)
    cleaned = cleaned.strip("._-")[:_MAX_SERIAL_PREFIX_LEN].rstrip("._-")
    prefix = cleaned or "emu"
    return f"{prefix}_{digest}"


def resolve_game_lock_path(
    *,
    simulator: bool,
    serial: str | None = None,
    lock_dir: str | Path | None = None,
) -> Path:
    base_dir = _default_game_lock_dir() if lock_dir is None else Path(lock_dir)
    if not simulator:
        return base_dir / _DEFAULT_LOCK_FILENAME
    key = sanitize_lock_serial(serial or "")
    return base_dir / f"{_EMULATOR_LOCK_PREFIX}{key}.lock"


def _coerce_int(value: object, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _try_normalize_host(host: str) -> str | None:
    try:
        return normalize_adb_host(host)
    except ValueError:
        return None


def _try_build_adb_endpoint(host: str, port: int) -> str | None:
    normalized_host = _try_normalize_host(host)
    if normalized_host is None:
        return None
    canonical_host = "127.0.0.1" if normalized_host == "localhost" else normalized_host
    try:
        return build_adb_endpoint(canonical_host, port)
    except ValueError:
        return None


def _resolve_mumu_serial(port: int, instance_number: int) -> str:
    resolved_instance = 0
    if port != 0:
        if port > _MUMU_BASE_ADB_PORT and port % _MUMU_PORT_STEP == 0:
            resolved_instance = (port - _MUMU_BASE_ADB_PORT) // _MUMU_PORT_STEP
    elif instance_number > 0:
        resolved_instance = instance_number
    return f"127.0.0.1:{resolved_instance * _MUMU_PORT_STEP + _MUMU_BASE_ADB_PORT}"


def _resolve_bluestacks_serial(host: str, port: int, instance_name: str) -> str | None:
    normalized_host = _try_normalize_host(host)
    if normalized_host in _LOCAL_ADB_HOSTS:
        if instance_name:
            return f"bluestacks:{instance_name.casefold()}"
        return _try_build_adb_endpoint(normalized_host, port) or "bluestacks:default"
    return _try_build_adb_endpoint(host, port)


def resolve_simulator_serial_from_config(config: object) -> str | None:
    simulator_type = _coerce_int(getattr(config, "simulator_type", _MUMU_SIMULATOR_TYPE), _MUMU_SIMULATOR_TYPE)
    port = _coerce_int(getattr(config, "simulator_port", 0), 0)
    if simulator_type == _MUMU_SIMULATOR_TYPE:
        mumu_instance = _coerce_int(getattr(config, "mumu_instance_number", 0), 0)
        return _resolve_mumu_serial(port, mumu_instance)

    host = str(getattr(config, "simulator_host", "127.0.0.1") or "").strip()
    if simulator_type == _BLUESTACKS_SIMULATOR_TYPE:
        instance_name = str(getattr(config, "bluestacks_instance_name", "") or "").strip()
        return _resolve_bluestacks_serial(host, port, instance_name)
    return _try_build_adb_endpoint(host, port)


def game_lock_path_for_config(config: object, *, lock_dir: str | Path | None = None) -> Path:
    simulator = bool(getattr(config, "simulator", False))
    serial = resolve_simulator_serial_from_config(config) if simulator else None
    return resolve_game_lock_path(simulator=simulator, serial=serial, lock_dir=lock_dir)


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
