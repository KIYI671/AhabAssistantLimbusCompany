"""主程序、引导更新器和安装进程共用的启动交接。只依赖标准库与 psutil。"""

import json
import os
import subprocess
from contextlib import contextmanager
from pathlib import Path

import psutil

_TEMP = Path("update_temp")
_OWNER = _TEMP / "install.owner"
_STARTS = _TEMP / "deferred_starts.jsonl"


@contextmanager
def launch_guard():
    """按安装目录串行化启动判断和进程交接，不在解压或等待用户时持锁。"""
    _TEMP.mkdir(exist_ok=True)
    with (_TEMP / "launch.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt

            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_LOCK, 1)
        else:
            import fcntl

            fcntl.flock(lock, fcntl.LOCK_EX)
        yield  # 关闭描述符时系统自动释放锁。


def _installing() -> bool:
    try:
        pid, started = _OWNER.read_text(encoding="ascii").split()
        process = psutil.Process(int(pid))
        return process.create_time() == float(started) and process.is_running()
    except (FileNotFoundError, ValueError, OverflowError, psutil.NoSuchProcess, psutil.AccessDenied):
        return False


def defer_if_installing(args: list[str]) -> bool:
    """启动锁内调用。普通启动直接让位，定时任务由重启后的首个主实例消费。"""
    if not _installing():
        return False
    if "start" in args:
        with _STARTS.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(args) + "\n")
    return True


def take_deferred_starts() -> list[list[str]]:
    """调用方已持有启动锁，且成功取得单实例监听端口。"""
    if not _STARTS.is_file():
        return []
    commands = []
    for line in _STARTS.read_bytes().splitlines():
        try:
            args = json.loads(line)
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(args, list) and "start" in args and all(isinstance(arg, str) for arg in args):
            commands.append(args)
    _STARTS.unlink()
    return commands


def launch_updater(args: list[str], *, handoff: bool = False) -> subprocess.Popen:
    """调用方持有启动锁。每次交接都记录存活到该阶段结束的 PyInstaller 引导进程。"""
    if not handoff and _installing():
        raise BlockingIOError("已有更新正在安装")
    # Popen 失败时仍由原进程持有安装状态，可以安全回退到原更新器。
    with _OWNER.open("a+", encoding="ascii") as stream:
        child = subprocess.Popen(args, creationflags=subprocess.DETACHED_PROCESS)
        try:
            started = psutil.Process(child.pid).create_time()
        except psutil.Error as exc:
            raise OSError("无法确认更新器启动状态") from exc
        stream.seek(0)
        stream.truncate()
        stream.write(f"{child.pid} {started}")
    return child


def restart_app() -> None:
    with launch_guard():
        _OWNER.unlink(missing_ok=True)
        os.startfile(os.path.abspath("AALC.exe"))
