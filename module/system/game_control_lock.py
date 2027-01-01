from __future__ import annotations

import errno
import hashlib
import os
import re
import sys
import threading
from collections.abc import Mapping, Sequence
from pathlib import Path

from module.logger import log
from module.system.instance_ipc import normalize_install_dir, resolve_install_dir
from utils.adb_endpoint import build_adb_endpoint, normalize_adb_host

if sys.platform == "win32":
    import msvcrt

    def _lock_fd_nonblocking(fd: int) -> None:
        if os.fstat(fd).st_size == 0:
            os.write(fd, b"0")
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)

    def _unlock_fd(fd: int) -> None:
        os.lseek(fd, 0, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
else:
    import fcntl

    def _lock_fd_nonblocking(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def _unlock_fd(fd: int) -> None:
        fcntl.flock(fd, fcntl.LOCK_UN)


_DEFAULT_LOCK_FILENAME = "aalc_game_control.lock"
_EMULATOR_LOCK_PREFIX = "aalc_game_control_emu_"
_INSTALL_DIR_LOCK_PREFIX = "aalc_dir_run_"
_INSTALL_DIR_HASH_LEN = 16
_APP_LOCK_SUBDIR = "AALC"
_POSIX_LOCK_SUBDIR = "aalc"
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


def _default_game_lock_dir(
    env: Mapping[str, str] | None = None,
    *,
    platform: str | None = None,
    home: Path | None = None,
) -> Path:
    environ = os.environ if env is None else env
    target_platform = sys.platform if platform is None else platform
    user_home = Path.home() if home is None else home
    if target_platform == "win32":
        # 避开 %TEMP%：Windows 远程桌面与 Child Session 开启 PerSessionTempDir 后按会话分流 %TEMP%。
        local_app_data = environ.get("LOCALAPPDATA", "").strip()
        base_dir = Path(local_app_data) if local_app_data else user_home / "AppData" / "Local"
        return base_dir / _APP_LOCK_SUBDIR
    if target_platform == "darwin":
        # 避开 $TMPDIR / /tmp：GUI 应用、launchd 与 SSH 启动时的临时目录可能不同。
        return user_home / "Library" / "Caches" / _APP_LOCK_SUBDIR
    # 避开 /tmp（systemd PrivateTmp 或独立挂载命名空间会拆成隔离视图）以及在无桌面会话中可能未设置的 XDG_RUNTIME_DIR。
    xdg_state = environ.get("XDG_STATE_HOME", "").strip()
    base_dir = Path(xdg_state) if xdg_state.startswith("/") else user_home / ".local" / "state"
    return base_dir / _POSIX_LOCK_SUBDIR


def default_game_lock_path(
    *,
    env: Mapping[str, str] | None = None,
    platform: str | None = None,
    home: Path | None = None,
) -> Path:
    return _default_game_lock_dir(env, platform=platform, home=home) / _DEFAULT_LOCK_FILENAME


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
    if not isinstance(value, (int, float, str)):
        return default
    try:
        return int(value)
    except ValueError:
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


def resolve_install_dir_lock_path(
    install_dir: str | Path | None = None,
    *,
    lock_dir: str | Path | None = None,
    env: Mapping[str, str] | None = None,
) -> Path:
    base_dir = _default_game_lock_dir(env) if lock_dir is None else Path(lock_dir)
    target_dir = resolve_install_dir() if install_dir is None else install_dir
    normalized = normalize_install_dir(target_dir)
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:_INSTALL_DIR_HASH_LEN]
    return base_dir / f"{_INSTALL_DIR_LOCK_PREFIX}{digest}.lock"


def game_lock_paths_for_config(
    config: object,
    *,
    install_dir: str | Path | None = None,
    lock_dir: str | Path | None = None,
) -> tuple[Path, Path]:
    # Acquire install-dir lock first so a contended same-dir twin never transiently locks the target.
    return (
        resolve_install_dir_lock_path(install_dir, lock_dir=lock_dir),
        game_lock_path_for_config(config, lock_dir=lock_dir),
    )


def _try_lock_fd(fd: int) -> bool:
    try:
        _lock_fd_nonblocking(fd)
        return True
    except OSError as exc:
        if exc.errno in _CONTENTION_ERRNOS:
            return False
        raise


def _normalize_lock_paths(
    lock_path: str | Path | Sequence[str | Path] | None,
) -> tuple[Path, ...]:
    if lock_path is None:
        return (default_game_lock_path(),)
    if isinstance(lock_path, (str, os.PathLike)):
        return (Path(lock_path),)
    seen: dict[str, Path] = {}
    for raw in lock_path:
        path = Path(raw)
        seen.setdefault(normalize_install_dir(path), path)
    if not seen:
        raise ValueError("lock_path must contain at least one path")
    return tuple(seen.values())


def _acquire_single_fd(path: Path) -> int | None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_CREAT | os.O_RDWR)
    try:
        if not _try_lock_fd(fd):
            os.close(fd)
            return None
    except Exception:
        os.close(fd)
        raise
    return fd


def _release_single_fd(fd: int) -> None:
    try:
        _unlock_fd(fd)
    finally:
        os.close(fd)


def _pop_and_release_all(fds: list[int]) -> None:
    first_exc: Exception | None = None
    while fds:
        fd = fds.pop()
        try:
            _release_single_fd(fd)
        except Exception as exc:
            if first_exc is None:
                first_exc = exc
            else:
                log.error(f"释放其余游戏控制锁句柄时发生附加异常: {exc}")
    if first_exc is not None:
        raise first_exc


class GameControlLock:
    def __init__(self, lock_path: str | Path | Sequence[str | Path] | None = None) -> None:
        self._lock_paths = _normalize_lock_paths(lock_path)
        self._thread_lock = threading.Lock()
        self._fds: list[int] = []
        self._contended_path: Path | None = None

    @property
    def lock_path(self) -> Path:
        return self._lock_paths[-1]

    @property
    def lock_paths(self) -> tuple[Path, ...]:
        return self._lock_paths

    @property
    def contended_path(self) -> Path | None:
        with self._thread_lock:
            return self._contended_path

    @property
    def is_held(self) -> bool:
        with self._thread_lock:
            return bool(self._fds)

    def try_acquire(self) -> bool:
        with self._thread_lock:
            if self._fds:
                raise RuntimeError("GameControlLock is already held by this instance")
            self._contended_path = None
            acquired: list[int] = []
            try:
                for path in self._lock_paths:
                    fd = _acquire_single_fd(path)
                    if fd is None:
                        self._contended_path = path
                        _pop_and_release_all(acquired)
                        return False
                    acquired.append(fd)
            except Exception:
                _pop_and_release_all(acquired)
                raise
            self._fds = acquired
            return True

    def release(self) -> None:
        with self._thread_lock:
            if not self._fds:
                return
            fds = self._fds
            self._fds = []
            _pop_and_release_all(fds)


def acquire_game_control_lock(
    lock_path: str | Path | Sequence[str | Path] | None = None,
) -> GameControlLock | None:
    lock = GameControlLock(lock_path)
    if not lock.try_acquire():
        return None
    return lock


def acquire_game_control_lock_for_config(
    config: object,
    *,
    lock_path: str | Path | Sequence[str | Path] | None = None,
    install_dir: str | Path | None = None,
    lock_dir: str | Path | None = None,
) -> GameControlLock | None:
    if lock_path is not None:
        return acquire_game_control_lock(lock_path)
    dir_lock_path, target_lock_path = game_lock_paths_for_config(
        config,
        install_dir=install_dir,
        lock_dir=lock_dir,
    )
    lock = GameControlLock((dir_lock_path, target_lock_path))
    if not lock.try_acquire():
        if lock.contended_path == dir_lock_path:
            log.warning(f"同安装目录运行锁已被占用 ({dir_lock_path.name})：同一安装目录下的其他任务正在运行")
        else:
            log.warning(f"目标游戏控制锁已被占用 ({target_lock_path.name})：其他实例正在操作该游戏目标")
        return None
    return lock
