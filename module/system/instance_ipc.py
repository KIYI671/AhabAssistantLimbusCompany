from __future__ import annotations

import ctypes
import hashlib
import json
import os
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Sequence
from multiprocessing.connection import Client, Listener
from pathlib import Path
from types import TracebackType
from typing import Protocol, Self

from module.logger import log

_HASH_LENGTH = 16
_PROTOCOL_VERSION = 1
_MAX_MESSAGE_BYTES = 65536
_ACK_OK = b"OK"
_DEFAULT_SEND_TIMEOUT = 2.0
_SERVER_READ_TIMEOUT = 1.0


class _Closable(Protocol):
    def close(self) -> None: ...


class _ByteConnection(_Closable, Protocol):
    def poll(self, timeout: float | None = 0.0) -> bool: ...
    def recv_bytes(self, maxlength: int | None = None) -> bytes: ...
    def send_bytes(self, buf: bytes, offset: int = 0, size: int | None = None) -> None: ...
    def __enter__(self) -> Self: ...
    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> object: ...


class InstanceArgsBuffer:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._handler: Callable[[list[str]], None] | None = None
        self._pending: list[list[str]] = []

    def submit(self, args: list[str]) -> None:
        snapshot = list(args)
        with self._lock:
            handler = self._handler
            if handler is None:
                self._pending.append(snapshot)
                return
        handler(snapshot)

    def attach(self, handler: Callable[[list[str]], None]) -> None:
        with self._lock:
            self._handler = handler
            queued = self._pending
            self._pending = []
        for args in queued:
            handler(args)


def get_current_windows_session_id() -> int | None:
    if os.name != "nt":
        return None
    session_id = ctypes.c_uint32()
    if not ctypes.windll.kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(session_id)):
        log.warning("获取当前 Windows 会话 ID 失败，回退为默认命名管道")
        return None
    return int(session_id.value)


def resolve_install_dir(
    *,
    frozen: bool | None = None,
    executable: str | Path | None = None,
    main_file: str | Path | None = None,
) -> Path:
    is_frozen = getattr(sys, "frozen", False) if frozen is None else frozen
    if is_frozen:
        exe_path = sys.executable if executable is None else executable
        return Path(exe_path).parent
    target_main = Path(__file__).resolve().parents[2] / "main.py" if main_file is None else Path(main_file)
    return target_main.parent


def normalize_install_dir(install_dir: str | Path) -> str:
    resolved = str(Path(install_dir).resolve())
    if os.name == "nt":
        return os.path.normcase(resolved)
    return resolved


def _build_windows_ipc_config(digest: str, session_id: int | None) -> tuple[str, str]:
    resolved_session = get_current_windows_session_id() if session_id is None else session_id
    # Windows \\.\pipe\* is machine-wide; include session ID so local RDP sessions stay isolated.
    prefix = "" if resolved_session is None else f"s{resolved_session}-"
    return rf"\\.\pipe\aalc-instance-{prefix}{digest}", "AF_PIPE"


def get_instance_ipc_config(
    install_dir: str | Path | None = None,
    *,
    session_id: int | None = None,
) -> tuple[str, str]:
    target_dir = resolve_install_dir() if install_dir is None else install_dir
    normalized = normalize_install_dir(target_dir)
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:_HASH_LENGTH]
    if os.name == "nt":
        return _build_windows_ipc_config(digest, session_id)
    sock_path = Path(tempfile.gettempdir()) / f"aalc-instance-{digest}.sock"
    return str(sock_path), "AF_UNIX"


def encode_args_payload(args: Sequence[str]) -> bytes:
    payload = json.dumps(
        {"v": _PROTOCOL_VERSION, "args": [str(arg) for arg in args]},
        ensure_ascii=False,
    ).encode("utf-8")
    if len(payload) > _MAX_MESSAGE_BYTES:
        raise ValueError(f"实例转发参数超过上限 ({len(payload)} > {_MAX_MESSAGE_BYTES} bytes)")
    return payload


def decode_args_payload(raw: bytes) -> list[str] | None:
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        return None
    if not isinstance(data, dict) or data.get("v") != _PROTOCOL_VERSION:
        return None
    raw_args = data.get("args")
    if not isinstance(raw_args, list) or not all(isinstance(item, str) for item in raw_args):
        return None
    return list(raw_args)


def _wait_windows_pipe(address: str, timeout: float) -> bool:
    # WaitNamedPipeW treats 0 as NMPWAIT_USE_DEFAULT_WAIT; clamp to >= 1 ms.
    timeout_ms = max(1, int(timeout * 1000))
    return bool(ctypes.windll.kernel32.WaitNamedPipeW(ctypes.c_wchar_p(address), ctypes.c_uint32(timeout_ms)))


def send_args_to_existing_instance(
    address: str,
    args: Sequence[str],
    *,
    family: str | None = None,
    timeout: float = _DEFAULT_SEND_TIMEOUT,
) -> bool:
    try:
        payload = encode_args_payload(args)
    except ValueError as exc:
        log.warning(f"无法转发实例参数: {exc}")
        return False

    deadline = time.monotonic() + max(timeout, 0.0)
    is_pipe = family == "AF_PIPE" or (family is None and os.name == "nt")
    if is_pipe and not _wait_windows_pipe(address, timeout):
        return False

    try:
        with Client(address, family=family, authkey=None) as conn:
            conn.send_bytes(payload)
            remaining = max(deadline - time.monotonic(), 0.0)
            if not conn.poll(remaining):
                return False
            return conn.recv_bytes(len(_ACK_OK)) == _ACK_OK
    except (OSError, EOFError):
        return False


def bind_instance_listener(address: str, *, family: str | None = None) -> Listener:
    is_unix = family == "AF_UNIX" or (family is None and os.name != "nt")
    if is_unix:
        sock_path = Path(address)
        if sock_path.exists():
            sock_path.unlink()
    return Listener(address, family=family, authkey=None)


def _close_quietly(resource: _Closable) -> None:
    try:
        resource.close()
    except OSError:
        pass


def _send_ack(conn: _ByteConnection) -> None:
    try:
        conn.send_bytes(_ACK_OK)
    except OSError:
        pass


def _handle_connection(
    conn: _ByteConnection,
    on_args: Callable[[list[str]], None],
    read_timeout: float,
) -> None:
    try:
        with conn:
            if not conn.poll(read_timeout):
                log.warning("等待实例转发参数超时")
                return
            args = decode_args_payload(conn.recv_bytes(_MAX_MESSAGE_BYTES))
            if args is None:
                log.warning("忽略格式无效的实例转发参数")
                return
            on_args(args)
            _send_ack(conn)
    except (EOFError, OSError) as exc:
        log.warning(f"读取实例转发参数失败: {exc}")
    except Exception:
        log.exception("处理实例转发参数时发生异常")


def _accept_connection(
    listener: Listener,
    stop_event: threading.Event | None,
) -> tuple[_ByteConnection | None, bool]:
    try:
        return listener.accept(), False
    except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError) as exc:
        log.warning(f"忽略异常断开的实例连接: {exc}")
        return None, False
    except OSError as exc:
        if stop_event is None or not stop_event.is_set():
            log.error(f"实例参数监听退出: {exc}")
        return None, True
    except Exception:
        log.exception("接收实例连接时发生异常")
        return None, True


def serve_instance_listener(
    listener: Listener,
    on_args: Callable[[list[str]], None],
    *,
    stop_event: threading.Event | None = None,
    read_timeout: float = _SERVER_READ_TIMEOUT,
) -> None:
    try:
        while stop_event is None or not stop_event.is_set():
            conn, should_stop = _accept_connection(listener, stop_event)
            if should_stop:
                return
            if conn is None:
                continue
            if stop_event is not None and stop_event.is_set():
                _close_quietly(conn)
                return
            _handle_connection(conn, on_args, read_timeout)
    finally:
        _close_quietly(listener)
