# coding: utf-8
# 来源：Small-tailqwq 的 AAALC（https://github.com/Small-tailqwq/AhabAssistantLimbusCompany）
# 原作者 Small-tailqwq 及贡献者，采用 GNU GPL-3.0 许可证。
# 本文件由该项目 commit 58f13cd9aa1095ecbebcf881f0c3af666a9b6a38 的
# DesktopClone.Windows/SessionBridge/{ObjectNamespace,SessionObjectBridge}.cs
# 移植为 Python 实现，保留原版权声明。
# 依据 GPL-3.0 第 13 条与 AALC 的 AGPL-3.0 组合，衍生作品沿用 GPL-3.0 授权。
"""让分身会话里的游戏复用主桌面 Steam 的登录态。

Windows 的命名内核对象按会话隔离在 ``\\Sessions\\<id>\\BaseNamedObjects``。
Steam 主实例在主桌面建的对象（``Steam3Master_SharedMemFile`` 等）在子会话里
看不见，游戏于是以为 Steam 没登录、尝试自己拉一个，触发单实例接管。

本模块用 ``ntdll.dll!NtCreateSymbolicLinkObject`` 在分身会话的对象目录里建
指向主会话同名对象的**临时符号链接**（句柄关闭即消失），并把游戏以挂起状态
创建：先按游戏 PID 建好 ``SteamGameStream_<pid>_*`` 链接，再恢复运行。这样
游戏全程只连主桌面那一个 Steam，不抢主桌面的客户端和游戏。

注意：Steam 必须以**普通权限**运行在主桌面。管理员权限的 Steam 建的对象
分身会话里的受限令牌打不开，桥接会失败（此时调用方应回退到原有启动方式）。
"""
from __future__ import annotations

import ctypes
import os
import re
import threading
import time
from ctypes import wintypes
from pathlib import Path

import psutil

# ---------------------------------------------------------------- NT 常量
STATUS_SUCCESS = 0
STATUS_MORE_ENTRIES = 0x105
STATUS_NAME_COLLISION = 0xC0000035

DIRECTORY_QUERY = 0x0001
SYMBOLIC_LINK_ALL_ACCESS = 0xF0001
OBJ_CASE_INSENSITIVE = 0x0040

CREATE_SUSPENDED = 0x00000004
CREATE_UNICODE_ENVIRONMENT = 0x00000400
THREAD_SUSPEND_RESUME = 0x0002

# SAFER：把管理员令牌降为普通权限（medium 完整性）。原方案里分身进程本身就是
# 受限令牌启动，游戏继承普通权限；我们这里分身 AALC 是管理员，必须显式降权，
# 否则普通权限的 Steam 打不开游戏在它会话里创建的高完整性对象。
SAFER_SCOPEID_USER = 0x0001
SAFER_LEVELID_NORMALUSER = 0x00020000
SAFER_LEVEL_OPEN = 0x0001

STEAM_APP_ID = "1973530"
READY_OBJECT = "Steam3Master_SharedMemFile"


# ---------------------------------------------------------------- NT 结构
class UNICODE_STRING(ctypes.Structure):
    _fields_ = [
        ("Length", wintypes.USHORT),
        ("MaximumLength", wintypes.USHORT),
        ("Buffer", ctypes.c_void_p),
    ]


class OBJECT_ATTRIBUTES(ctypes.Structure):
    _fields_ = [
        ("Length", wintypes.ULONG),
        ("RootDirectory", wintypes.HANDLE),
        ("ObjectName", ctypes.POINTER(UNICODE_STRING)),
        ("Attributes", wintypes.ULONG),
        ("SecurityDescriptor", ctypes.c_void_p),
        ("SecurityQualityOfService", ctypes.c_void_p),
    ]


class OBJECT_DIRECTORY_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("Name", UNICODE_STRING),
        ("TypeName", UNICODE_STRING),
    ]


class STARTUPINFOW(ctypes.Structure):
    _fields_ = [
        ("cb", wintypes.DWORD),
        ("lpReserved", wintypes.LPWSTR),
        ("lpDesktop", wintypes.LPWSTR),
        ("lpTitle", wintypes.LPWSTR),
        ("dwX", wintypes.DWORD),
        ("dwY", wintypes.DWORD),
        ("dwXSize", wintypes.DWORD),
        ("dwYSize", wintypes.DWORD),
        ("dwXCountChars", wintypes.DWORD),
        ("dwYCountChars", wintypes.DWORD),
        ("dwFillAttribute", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("wShowWindow", wintypes.WORD),
        ("cbReserved2", wintypes.WORD),
        ("lpReserved2", ctypes.c_void_p),
        ("hStdInput", wintypes.HANDLE),
        ("hStdOutput", wintypes.HANDLE),
        ("hStdError", wintypes.HANDLE),
    ]


class PROCESS_INFORMATION(ctypes.Structure):
    _fields_ = [
        ("hProcess", wintypes.HANDLE),
        ("hThread", wintypes.HANDLE),
        ("dwProcessId", wintypes.DWORD),
        ("dwThreadId", wintypes.DWORD),
    ]


# ---------------------------------------------------------------- 原生函数
_ntdll = ctypes.WinDLL("ntdll.dll", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32.dll", use_last_error=True)
_advapi32 = ctypes.WinDLL("advapi32.dll", use_last_error=True)

_NtOpenDirectoryObject = _ntdll.NtOpenDirectoryObject
_NtOpenDirectoryObject.argtypes = [
    ctypes.POINTER(wintypes.HANDLE),
    wintypes.DWORD,
    ctypes.POINTER(OBJECT_ATTRIBUTES),
]
_NtOpenDirectoryObject.restype = ctypes.c_long

_NtQueryDirectoryObject = _ntdll.NtQueryDirectoryObject
_NtQueryDirectoryObject.argtypes = [
    wintypes.HANDLE,
    ctypes.c_void_p,
    wintypes.ULONG,
    ctypes.c_ubyte,  # BOOLEAN: 1 字节，不能用 c_int
    ctypes.c_ubyte,
    ctypes.POINTER(wintypes.ULONG),
    ctypes.POINTER(wintypes.ULONG),
]
_NtQueryDirectoryObject.restype = ctypes.c_long

_NtCreateSymbolicLinkObject = _ntdll.NtCreateSymbolicLinkObject
_NtCreateSymbolicLinkObject.argtypes = [
    ctypes.POINTER(wintypes.HANDLE),
    wintypes.DWORD,
    ctypes.POINTER(OBJECT_ATTRIBUTES),
    ctypes.POINTER(UNICODE_STRING),
]
_NtCreateSymbolicLinkObject.restype = ctypes.c_long

_NtClose = _ntdll.NtClose
_NtClose.argtypes = [wintypes.HANDLE]
_NtClose.restype = ctypes.c_long

_CreateProcessW = _kernel32.CreateProcessW
_CreateProcessW.argtypes = [
    wintypes.LPCWSTR,
    wintypes.LPWSTR,
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.BOOL,
    wintypes.DWORD,
    ctypes.c_void_p,
    wintypes.LPCWSTR,
    ctypes.POINTER(STARTUPINFOW),
    ctypes.POINTER(PROCESS_INFORMATION),
]
_CreateProcessW.restype = wintypes.BOOL

_ResumeThread = _kernel32.ResumeThread
_ResumeThread.argtypes = [wintypes.HANDLE]
_ResumeThread.restype = wintypes.DWORD

_TerminateProcess = _kernel32.TerminateProcess
_TerminateProcess.argtypes = [wintypes.HANDLE, wintypes.UINT]
_TerminateProcess.restype = wintypes.BOOL

_CloseHandle = _kernel32.CloseHandle
_CloseHandle.argtypes = [wintypes.HANDLE]
_CloseHandle.restype = wintypes.BOOL

# SAFER：把当前管理员令牌降权成 medium 完整性的普通用户令牌。
_SaferCreateLevel = _advapi32.SaferCreateLevel
_SaferCreateLevel.argtypes = [
    wintypes.DWORD,
    wintypes.DWORD,
    wintypes.DWORD,
    ctypes.POINTER(wintypes.HANDLE),
    ctypes.c_void_p,
]
_SaferCreateLevel.restype = wintypes.BOOL

_SaferComputeTokenFromLevel = _advapi32.SaferComputeTokenFromLevel
_SaferComputeTokenFromLevel.argtypes = [
    wintypes.HANDLE,
    wintypes.HANDLE,
    ctypes.POINTER(wintypes.HANDLE),
    wintypes.DWORD,
    ctypes.c_void_p,
]
_SaferComputeTokenFromLevel.restype = wintypes.BOOL

_SaferCloseLevel = _advapi32.SaferCloseLevel
_SaferCloseLevel.argtypes = [wintypes.HANDLE]
_SaferCloseLevel.restype = wintypes.BOOL

# CreateProcessAsUserW：用降权令牌创建挂起的游戏进程。
_CreateProcessAsUserW = _advapi32.CreateProcessAsUserW
_CreateProcessAsUserW.argtypes = [
    wintypes.HANDLE,
    wintypes.LPCWSTR,
    wintypes.LPWSTR,
    ctypes.c_void_p,
    ctypes.c_void_p,
    wintypes.BOOL,
    wintypes.DWORD,
    ctypes.c_void_p,
    wintypes.LPCWSTR,
    ctypes.POINTER(STARTUPINFOW),
    ctypes.POINTER(PROCESS_INFORMATION),
]
_CreateProcessAsUserW.restype = wintypes.BOOL


def _ntstatus(status: int) -> int:
    """NTSTATUS 用有符号 c_long 接收，统一转成无符号比较。"""
    return status & 0xFFFFFFFF


def session_directory(session_id: int) -> str:
    return rf"\Sessions\{session_id}\BaseNamedObjects"


def my_session_id() -> int:
    sid = wintypes.DWORD()
    _kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(sid))
    return int(sid.value)


def _make_unicode_string(text: str, buffer: ctypes.Array | None) -> UNICODE_STRING:
    return UNICODE_STRING(
        len(text) * 2,
        len(text) * 2 + 2,
        ctypes.cast(buffer, ctypes.c_void_p).value if buffer is not None else None,
    )


def _open_directory(directory: str) -> wintypes.HANDLE:
    text = ctypes.create_unicode_buffer(directory)
    name = _make_unicode_string(directory, text)
    attrs = OBJECT_ATTRIBUTES(
        ctypes.sizeof(OBJECT_ATTRIBUTES),
        None,
        ctypes.pointer(name),
        OBJ_CASE_INSENSITIVE,
        None,
        None,
    )
    handle = wintypes.HANDLE()
    status = _ntstatus(_NtOpenDirectoryObject(ctypes.byref(handle), DIRECTORY_QUERY, ctypes.byref(attrs)))
    if status != STATUS_SUCCESS:
        raise OSError(f"打开对象目录 {directory} 失败：0x{status:08X}")
    return handle


def list_objects(directory: str) -> list[str]:
    """枚举 NT 对象目录下的对象名。"""
    handle = _open_directory(directory)
    buffer = ctypes.create_string_buffer(64 * 1024)
    names: list[str] = []
    context = wintypes.ULONG(0)
    restart = True
    try:
        while True:
            status = _ntstatus(
                _NtQueryDirectoryObject(
                    handle,
                    buffer,
                    len(buffer),
                    0,  # ReturnSingleEntry = FALSE
                    1 if restart else 0,
                    ctypes.byref(context),
                    None,
                )
            )
            restart = False
            if status not in (STATUS_SUCCESS, STATUS_MORE_ENTRIES):
                break
            entry_size = ctypes.sizeof(OBJECT_DIRECTORY_INFORMATION)
            for offset in range(0, len(buffer) - entry_size + 1, entry_size):
                info = ctypes.cast(
                    ctypes.byref(buffer, offset), ctypes.POINTER(OBJECT_DIRECTORY_INFORMATION)
                ).contents
                if not info.Name.Buffer:
                    break
                names.append(ctypes.wstring_at(info.Name.Buffer, info.Name.Length // 2))
            if status == STATUS_SUCCESS:
                break
    finally:
        _NtClose(handle)
    return names


def create_symbolic_link(path: str, target: str) -> tuple[int, wintypes.HANDLE]:
    """创建临时符号链接；句柄关闭后链接自动消失。"""
    path_text = ctypes.create_unicode_buffer(path)
    target_text = ctypes.create_unicode_buffer(target)
    path_name = _make_unicode_string(path, path_text)
    target_name = _make_unicode_string(target, target_text)
    attrs = OBJECT_ATTRIBUTES(
        ctypes.sizeof(OBJECT_ATTRIBUTES),
        None,
        ctypes.pointer(path_name),
        OBJ_CASE_INSENSITIVE,
        None,
        None,
    )
    handle = wintypes.HANDLE()
    status = _ntstatus(
        _NtCreateSymbolicLinkObject(
            ctypes.byref(handle), SYMBOLIC_LINK_ALL_ACCESS, ctypes.byref(attrs), ctypes.byref(target_name)
        )
    )
    return status, handle


def _process_session(pid: int) -> int | None:
    import win32ts

    try:
        return int(win32ts.ProcessIdToSessionId(pid))
    except Exception:
        return None


def _process_alive(pid: int) -> bool:
    try:
        proc = psutil.Process(pid)
        return proc.is_running() and proc.status() != psutil.STATUS_ZOMBIE
    except psutil.Error:
        return False


def _environment_block(extra: dict[str, str]) -> ctypes.Array:
    variables = dict(os.environ)
    variables.update(extra)
    block = "\0".join(f"{key}={value}" for key, value in variables.items()) + "\0\0"
    return ctypes.create_unicode_buffer(block)


def find_steam_session(timeout: float = 120.0, log=None) -> int | None:
    """找到 Steam 主实例所在会话；没有就绪对象则继续等。

    优先本会话（分身内如果 Steam 本来就可用，不需要桥接）。
    """
    deadline = time.monotonic() + timeout
    while True:
        sessions: set[int] = set()
        for proc in psutil.process_iter(["name"]):
            if (proc.info["name"] or "").lower() != "steam.exe":
                continue
            sid = _process_session(proc.pid)
            if sid is not None:
                sessions.add(sid)
        mine = my_session_id()
        for sid in sorted(sessions, key=lambda value: (value != mine, value)):
            try:
                if READY_OBJECT.casefold() in {name.casefold() for name in list_objects(session_directory(sid))}:
                    return sid
            except OSError:
                continue
        if time.monotonic() >= deadline:
            return None
        if log:
            log.debug("桌面分身：等待主桌面 Steam 就绪对象…")
        time.sleep(1.0)


class SteamSessionBridge:
    """持有临时符号链接的生命周期；close() 后链接立即消失。"""

    def __init__(self, provider_session: int, app_id: str = STEAM_APP_ID, log=None):
        self.provider = int(provider_session)
        self.session = my_session_id()
        self.app_id = str(app_id)
        self.log = log
        self._links: dict[str, wintypes.HANDLE] = {}
        self._process_links: dict[int, list[str]] = {}
        self._closed = False

    def _link(self, name: str) -> int:
        if name in self._links:
            return STATUS_SUCCESS
        status, handle = create_symbolic_link(
            rf"{session_directory(self.session)}\{name}",
            rf"{session_directory(self.provider)}\{name}",
        )
        if status == STATUS_SUCCESS:
            self._links[name] = handle
        return status

    def mirror(self) -> None:
        """把主会话里新出现的 steam 对象补链到分身会话。"""
        own = {name.casefold() for name in list_objects(session_directory(self.session))}
        for name in list_objects(session_directory(self.provider)):
            if "steam" not in name.casefold() or name.casefold() in own:
                continue
            status = self._link(name)
            if status not in (STATUS_SUCCESS, STATUS_NAME_COLLISION) and self.log:
                self.log.debug(f"桌面分身：镜像 Steam 对象 {name} 失败 0x{status:08X}")

    def prepare_process(self, pid: int) -> None:
        """游戏按自身 PID 建的对象必须先建链接，落在 Steam 会话里。"""
        for name in (
            f"SteamGameStream_{pid}_mutex-IPCWrapper",
            f"SteamGameStream_{pid}_mem-IPCWrapper",
            f"SteamOverlayRunning_{self.app_id}-IPCWrapper",
        ):
            status = self._link(name)
            if status not in (STATUS_SUCCESS, STATUS_NAME_COLLISION):
                raise OSError(f"为游戏 {pid} 建立 Steam 对象链接 {name} 失败：0x{status:08X}")
            self._process_links.setdefault(pid, []).append(name)
        self.mirror()

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        for handle in self._links.values():
            _NtClose(handle)
        self._links.clear()
        self._process_links.clear()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def _create_normal_user_token(log=None) -> wintypes.HANDLE | None:
    """把当前进程令牌降为普通用户（medium 完整性），失败返回 None。

    SAFER_LEVELID_NORMALUSER 去掉管理员组/特权并降完整性到 medium，
    和主桌面普通权限运行的 Steam 对齐。句柄由调用方 CloseHandle。
    """
    level = wintypes.HANDLE()
    if not _SaferCreateLevel(
        SAFER_SCOPEID_USER, SAFER_LEVELID_NORMALUSER, SAFER_LEVEL_OPEN, ctypes.byref(level), None
    ):
        if log:
            log.warning(f"桌面分身：SaferCreateLevel 失败（WinError {ctypes.get_last_error()}），用原令牌启动")
        return None
    try:
        token = wintypes.HANDLE()
        if not _SaferComputeTokenFromLevel(level, None, ctypes.byref(token), 0, None):
            if log:
                log.warning(f"桌面分身：SaferComputeTokenFromLevel 失败（WinError {ctypes.get_last_error()}），用原令牌启动")
            return None
        return token
    finally:
        _SaferCloseLevel(level)


def launch_game_in_twin(
    executable: str,
    provider_session: int,
    *,
    app_id: str = STEAM_APP_ID,
    log=None,
) -> tuple[int, SteamSessionBridge]:
    """以挂起状态启动游戏，先建好对象链接再恢复，返回 (pid, bridge)。

    bridge 必须由调用方持有到游戏连上 Steam 之后；close() 后链接消失。
    """
    if not os.path.isfile(executable):
        raise FileNotFoundError(executable)

    bridge = SteamSessionBridge(provider_session, app_id=app_id, log=log)
    try:
        command_line = ctypes.create_unicode_buffer(f'"{executable}"')
        environment = _environment_block({"SteamAppId": app_id, "SteamGameId": app_id})
        startup = STARTUPINFOW()
        startup.cb = ctypes.sizeof(STARTUPINFOW)
        info = PROCESS_INFORMATION()

        # 降权到普通权限：原方案里分身进程是受限令牌，游戏继承 medium 完整性，
        # 和主桌面普通权限的 Steam 对得上。我们这里 AALC 是管理员，直接
        # CreateProcessW 会让游戏拿 high 令牌，Steam 打不开游戏建的对象而卡登录。
        # 降权失败就回退原来的 CreateProcessW，不比现状更差。
        token = _create_normal_user_token(log)
        created = False
        if token is not None:
            try:
                created = bool(
                    _CreateProcessAsUserW(
                        token,
                        executable,
                        command_line,
                        None,
                        None,
                        False,
                        CREATE_SUSPENDED | CREATE_UNICODE_ENVIRONMENT,
                        environment,
                        os.path.dirname(executable),
                        ctypes.byref(startup),
                        ctypes.byref(info),
                    )
                )
                if not created:
                    err = ctypes.get_last_error()
                    if log:
                        log.warning(f"桌面分身：普通权限启动游戏失败（WinError {err}），回退管理员令牌")
            finally:
                _CloseHandle(token)
        if not created:
            ok = _CreateProcessW(
                executable,
                command_line,
                None,
                None,
                False,
                CREATE_SUSPENDED | CREATE_UNICODE_ENVIRONMENT,
                environment,
                os.path.dirname(executable),
                ctypes.byref(startup),
                ctypes.byref(info),
            )
            if not ok:
                raise ctypes.WinError(ctypes.get_last_error())

        pid = int(info.dwProcessId)
        try:
            bridge.mirror()
            bridge.prepare_process(pid)
            if _ResumeThread(info.hThread) == 0xFFFFFFFF:
                raise ctypes.WinError(ctypes.get_last_error())
            if log:
                log.info(f"桌面分身：Steam 对象桥接启动游戏 PID={pid}，主桌面会话={provider_session}")
            return pid, bridge
        except Exception:
            _TerminateProcess(info.hProcess, 1)
            bridge.close()
            raise
        finally:
            _CloseHandle(info.hThread)
            _CloseHandle(info.hProcess)
    except Exception:
        bridge.close()
        raise


# ---------------------------------------------------------------- 分身集成
_active_bridge: SteamSessionBridge | None = None
_active_game_pid: int | None = None
_guard_lock = threading.Lock()


def _bridge_guard(bridge: SteamSessionBridge, pid: int) -> None:
    """游戏活着时持续补链，退出后释放符号链接。"""
    while True:
        time.sleep(1.0)
        if not _process_alive(pid):
            bridge.close()
            with _guard_lock:
                if _active_bridge is bridge:
                    globals()["_active_bridge"] = None
            return
        try:
            bridge.mirror()
        except Exception:
            pass


def find_game_executable(configured_path: str = "", *, log=None) -> str | None:
    """自动定位 LimbusCompany.exe，不依赖用户在设置里填对路径。

    来源：Small-tailqwq AAALC 的 ``GameInstallationLocator.cs``（GPL-3.0），
    移植为 Python。搜索顺序：配置路径 → Steam 卸载项 InstallLocation →
    Steam 注册表根 → 每个 libraryfolders.vdf 库 → appmanifest installdir。
    要求同目录存在 ``LimbusCompany_Data``，避免命中同名无关文件。
    """
    import winreg

    exe_name = "LimbusCompany.exe"
    candidates: list[str] = []

    def add(path: str | None) -> None:
        if not path:
            return
        expanded = os.path.expandvars(str(path).strip().strip('"'))
        try:
            candidates.append(str(Path(expanded).resolve()))
        except OSError:
            candidates.append(expanded)

    add(configured_path)

    steam_roots: set[str] = set()
    views = (0x200, 0x100)  # KEY_WOW64_64KEY, KEY_WOW64_32KEY
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        for view in views:
            try:
                with winreg.OpenKey(hive, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\Steam App 1973530", 0, winreg.KEY_READ | view) as key:
                    add(winreg.QueryValueEx(key, "InstallLocation")[0])
            except OSError:
                pass
            try:
                with winreg.OpenKey(hive, r"SOFTWARE\Valve\Steam", 0, winreg.KEY_READ | view) as key:
                    name = "SteamPath" if hive == winreg.HKEY_CURRENT_USER else "InstallPath"
                    add(winreg.QueryValueEx(key, name)[0])
                    steam_roots.add(os.path.normcase(str(winreg.QueryValueEx(key, name)[0]).strip().strip('"')))
            except OSError:
                pass

    def vdf_values(file: Path, key: str) -> list[str]:
        try:
            text = file.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return []
        return [m.replace(r"\\", "\\") for m in re.findall(rf'"{key}"\s*"([^"]+)"', text)]

    for root in steam_roots:
        for library in [root] + vdf_values(Path(root) / "steamapps" / "libraryfolders.vdf", "path"):
            apps = Path(library) / "steamapps"
            for install in vdf_values(apps / f"appmanifest_{STEAM_APP_ID}.acf", "installdir"):
                add(str(apps / "common" / install))

    seen: set[str] = set()
    for directory in candidates:
        key = os.path.normcase(directory)
        if key in seen:
            continue
        seen.add(key)
        exe = Path(directory) / exe_name
        if exe.is_file() and (exe.parent / "LimbusCompany_Data").is_dir():
            return str(exe)
    if log:
        log.warning("桌面分身：未能自动定位 LimbusCompany.exe，配置路径与 Steam 库均未找到")
    return None


def try_bridged_launch(executable: str, *, log=None, wait_seconds: float = 15.0) -> int | None:
    """分身里尝试借用主桌面 Steam 启动游戏，成功返回游戏 PID，不适用返回 None。

    None 表示「不该走桥接」或「桥接不可用」，调用方应回退到 steam:// 流程。
    """
    global _active_bridge, _active_game_pid

    from utils.desktop_twin_env import in_desktop_twin

    if not in_desktop_twin():
        return None
    provider = find_steam_session(wait_seconds, log)
    if provider is None:
        if log:
            log.warning(f"桌面分身：{wait_seconds:0.0f} 秒内没有检测到主桌面 Steam，回退到 steam:// 启动")
        return None
    if provider == my_session_id():
        # 分身会话里 Steam 本来就可用，不需要桥接。
        return None

    pid, bridge = launch_game_in_twin(executable, provider, log=log)
    _active_bridge = bridge
    _active_game_pid = pid
    threading.Thread(target=_bridge_guard, args=(bridge, pid), daemon=True).start()
    return pid
