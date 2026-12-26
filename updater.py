import ctypes
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import traceback
from contextlib import redirect_stderr, redirect_stdout
from ctypes import wintypes
from pathlib import Path, PurePosixPath

import psutil

from module.update.handoff import launch_guard, launch_updater, restart_app


class UpdateManifestError(ValueError):
    """更新清单包含不能安全应用的内容。"""


class UpdateCancelled(Exception):
    """用户在失败提示中取消了更新。"""


class Updater:
    """应用程序更新器，负责检查、下载、解压和安装最新版本的应用程序。"""

    TOTAL_STEPS = 6

    def __init__(self, file_name=None, *, ask_retry=None):
        self.ask_retry = ask_retry
        self.updater_name = "AALC Updater.exe"
        self.apply_updater_name = "AALC Updater.apply.exe"

        self.temp_path = os.path.abspath("./update_temp")
        os.makedirs(self.temp_path, exist_ok=True)

        self.file_name = file_name

        self.cover_folder_path = os.path.abspath("./")

        self.exe_path = os.path.abspath("./assets/binary/7za.exe")
        self.delete_folder_path = os.path.abspath("./assets/images")
        self.changes_file_path = os.path.abspath("./update_temp/changes.json")
        self.pending_update_file_path = os.path.abspath("./update_temp/pending_update.json")

        if self.file_name is None:
            self.download_file_path = None
            self.extract_folder_path = self.temp_path
        else:
            self.download_file_path = os.path.join(self.temp_path, self.file_name)
            # 分版本缓存文件名不改变发布包内的 AALC/ 根目录。
            stem = "AALC" if self.file_name.startswith("AALC_") else Path(self.file_name).stem
            self.extract_folder_path = os.path.join(self.temp_path, stem)

        self._incremental_update_plan = None
        self._expected_version = None

    def _run_with_retry(self, message, action):
        """只重试失败的操作，取消时保留更新包并中止后续步骤。"""
        while True:
            try:
                return action()
            except Exception as exc:
                if self.ask_retry is None:
                    raise
                traceback.print_exc()
                if not self.ask_retry(message, str(exc)):
                    raise UpdateCancelled from exc

    def extract_file(self):
        """解压下载的文件。"""
        print("开始解压...")
        self._reset_extraction_workspace()
        if os.path.exists(self.exe_path):
            subprocess.run(
                [self.exe_path, "x", self.download_file_path, f"-o{self.temp_path}", "-aoa", "-y", "-sccUTF-8"],
                check=True,
                stdin=subprocess.DEVNULL,
                stdout=sys.stdout,
                stderr=subprocess.STDOUT,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
        else:
            shutil.unpack_archive(self.download_file_path, self.temp_path)
        print("解压完成")

    def _reset_extraction_workspace(self):
        """清理本次解压目标，避免复用上一次更新残留的载荷或清单。"""
        if not self.download_file_path:
            return

        if self.extract_folder_path and os.path.isdir(self.extract_folder_path):
            shutil.rmtree(self.extract_folder_path)
        if self.changes_file_path and os.path.exists(self.changes_file_path):
            os.remove(self.changes_file_path)

    def cover_folder(self):
        """覆盖安装最新版本的文件。"""
        if self._incremental_update_plan is not None:
            self._apply_incremental_update()
        else:
            # 全量覆盖前暂存原图片。失败重试复用同一份备份，取消则恢复。
            images = Path(self.delete_folder_path)
            backup = None
            if images.is_dir():
                backup = Path(tempfile.mkdtemp(prefix="previous-", dir=self.temp_path))
                self._run_with_retry("无法暂存旧图片，请解除占用后重试。", lambda: images.rename(backup / "images"))
            print("开始覆盖安装...")
            try:
                self._run_with_retry(
                    "覆盖安装失败。请关闭可能占用文件的程序后重试。取消后可能需要手动重新安装。",
                    lambda: shutil.copytree(self.extract_folder_path, self.cover_folder_path, dirs_exist_ok=True),
                )
            except Exception:
                if backup is not None:
                    if images.exists():
                        images.rename(backup / "partial")
                    (backup / "images").rename(images)
                    self._cleanup_tree(backup, "残留图片目录")
                raise
            if backup is not None:
                self._cleanup_tree(backup, "旧图片目录")
            print("覆盖安装完成")

    def _apply_incremental_update(self):
        """根据 changes.json 执行增量更新。"""
        changes = self._incremental_update_plan or self._load_incremental_update_plan()
        retry_msg = "增量更新失败。请关闭可能占用文件的程序后重试。取消后可能需要手动重新安装。"

        print("检测到增量更新清单，执行增量更新...")

        for dir_path, full_path in changes["deleted_dir"]:

            def _remove_dir(path=full_path, label=dir_path):
                try:
                    shutil.rmtree(path)
                    print(f"删除目录: {label}")
                except FileNotFoundError:
                    print(f"删除目录不存在: {label}")

            self._run_with_retry(retry_msg, _remove_dir)

        for file_path, full_path in changes["deleted"]:

            def _remove_file(path=full_path, label=file_path):
                try:
                    os.remove(path)
                    print(f"删除文件: {label}")
                except FileNotFoundError:
                    print(f"删除文件不存在: {label}")

            self._run_with_retry(retry_msg, _remove_file)

        for dir_path, full_path in changes["added_dir"]:
            os.makedirs(full_path, exist_ok=True)
            print(f"创建目录: {dir_path}")

        for op_label, entries in (("新增文件", changes["added"]), ("更新文件", changes["modified"])):
            for file_path, src, dst in entries:

                def _copy_file(source=src, target=dst, label=file_path, action_label=op_label):
                    os.makedirs(os.path.dirname(target), exist_ok=True)
                    shutil.copy2(source, target)
                    print(f"{action_label}: {label}")

                self._run_with_retry(retry_msg, _copy_file)

        print("增量更新完成")

    def _normalize_manifest_path(self, relative_path):
        """兼容带归档根目录前缀与普通相对路径的增量清单。"""
        if not isinstance(relative_path, str) or not relative_path or "\0" in relative_path:
            raise UpdateManifestError("更新清单包含空路径或非字符串路径")

        portable_path = relative_path.replace("\\", "/")
        if portable_path.startswith("/") or (len(portable_path) >= 2 and portable_path[1] == ":"):
            raise UpdateManifestError(f"更新清单包含绝对路径: {relative_path}")

        raw_parts = PurePosixPath(portable_path).parts
        if any(part == ".." or ":" in part for part in raw_parts):
            raise UpdateManifestError(f"更新清单包含非法相对路径: {relative_path}")

        parts = [part for part in raw_parts if part not in ("", ".")]
        if not parts:
            raise UpdateManifestError("更新清单包含空路径")

        archive_root_name = os.path.basename(os.path.normpath(self.extract_folder_path))
        if os.path.normcase(parts[0]) == os.path.normcase(archive_root_name):
            parts = parts[1:]

        if not parts:
            raise UpdateManifestError("更新清单不能指向归档根目录")

        return os.path.join(*parts)

    @staticmethod
    def _resolve_path_within_root(root_path, relative_path):
        """解析路径并拒绝经父目录或链接离开可信根目录的情况。"""
        try:
            root = Path(root_path).resolve()
            candidate = (root / relative_path).resolve()
        except OSError as exc:
            raise UpdateManifestError(f"无法解析更新清单路径: {relative_path}") from exc
        try:
            candidate.relative_to(root)
        except ValueError as exc:
            raise UpdateManifestError(f"更新清单路径逃离可信根目录: {relative_path}") from exc
        return os.fspath(candidate)

    def _load_incremental_update_plan(self):
        try:
            with open(self.changes_file_path, "r", encoding="utf-8") as f:
                raw_changes = json.load(f)
        except (OSError, json.JSONDecodeError) as exc:
            raise UpdateManifestError("无法读取更新清单") from exc

        if not isinstance(raw_changes, dict):
            raise UpdateManifestError("更新清单必须是对象")

        plan = {"deleted_dir": [], "deleted": [], "added_dir": [], "added": [], "modified": []}
        for operation, entries in raw_changes.items():
            if operation not in plan:
                raise UpdateManifestError(f"更新清单包含未知操作: {operation}")
            if not isinstance(entries, list):
                raise UpdateManifestError(f"更新清单操作 {operation} 必须是路径列表")

            for original_path in entries:
                normalized_path = self._normalize_manifest_path(original_path)
                target_path = self._resolve_path_within_root(self.cover_folder_path, normalized_path)
                if operation in {"added", "modified"}:
                    source_path = self._resolve_path_within_root(self.extract_folder_path, normalized_path)
                    plan[operation].append((original_path, source_path, target_path))
                else:
                    plan[operation].append((original_path, target_path))

        return plan

    def _check_cached_package(self):
        """下载时记录的摘要用于识别落盘后损坏或被换掉的包。兼容旧版手动安装。"""
        marker = Path(self.pending_update_file_path)
        if not self.file_name or not marker.is_file():
            return
        data = json.loads(marker.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("file_name") != self.file_name:
            raise UpdateManifestError("待安装记录与安装包不匹配")
        expected = data.get("sha256")
        if expected:
            with open(self.download_file_path, "rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                    raise UpdateManifestError("更新包校验失败，请重新下载")
        self._expected_version = data.get("version")

    def validate_update_payload(self):
        """在终止进程和更改安装目录前检查版本、清单及文件完整性。"""
        self._incremental_update_plan = None
        version_path = Path(self.extract_folder_path, "assets/config/version.txt")
        if self._expected_version and version_path.is_file():
            actual = version_path.read_text(encoding="utf-8").strip().lstrip("Vv")
            if actual != self._expected_version.lstrip("Vv"):
                raise UpdateManifestError("解压后的版本与待安装记录不匹配，请重新下载")
        if not os.path.exists(self.changes_file_path):
            if not Path(self.extract_folder_path, "AALC.exe").is_file():
                raise UpdateManifestError("完整更新包缺少 AALC.exe")
            return
        self._incremental_update_plan = self._load_incremental_update_plan()
        for operation in ("added", "modified"):
            for label, source, _ in self._incremental_update_plan[operation]:
                if not os.path.isfile(source):
                    raise UpdateManifestError(f"增量更新包缺少文件: {label}")

    def _get_extracted_updater_path(self):
        return os.path.join(self.extract_folder_path, self.updater_name)

    def _get_staged_updater_path(self):
        return os.path.join(self.temp_path, self.apply_updater_name)

    def _prepare_update_payload(self, apply_mode):
        # 引导进程已解压过同一归档（handoff 只发生在解压成功后），apply 模式直接复用，避免重复解压。
        if apply_mode and os.path.isdir(self.extract_folder_path) and os.listdir(self.extract_folder_path):
            print("复用引导进程的解压结果...")
            return
        self._run_with_retry("解压失败。若多次重试仍失败，请重新下载更新包。", self.extract_file)

    def _handoff_to_new_updater(self, current_executable=None):
        if not self.file_name:
            return False

        extracted_updater_path = self._get_extracted_updater_path()
        if not os.path.exists(extracted_updater_path):
            return False

        current_executable_path = os.path.abspath(current_executable or sys.argv[0])
        staged_updater_path = self._get_staged_updater_path()

        try:
            if os.path.abspath(extracted_updater_path) == current_executable_path:
                return False

            shutil.copy2(extracted_updater_path, staged_updater_path)
            with launch_guard():
                launch_updater([staged_updater_path, "--apply-update", self.file_name], handoff=True)
            print("已切换到新版本更新器继续更新...")
            return True
        except Exception as e:
            print(f"切换到新版本更新器失败，将继续使用当前更新器: {e}")
            return False

    def terminate_processes(self):
        """终止相关进程以准备更新。"""
        print("开始终止进程...")
        install_root = os.path.normcase(os.path.abspath(self.cover_folder_path)) + os.sep
        temp_root = os.path.normcase(self.temp_path) + os.sep
        for proc in psutil.process_iter(attrs=["pid", "name"]):
            if proc.pid == os.getpid():
                continue  # 更新器自身位于 update_temp（安装根目录内），不能杀自己
            try:
                exe_path = proc.exe()
            except (psutil.AccessDenied, psutil.NoSuchProcess):
                continue
            # 保留临时目录中的更新器及其 PyInstaller 父进程。
            if os.path.normcase(exe_path).startswith(temp_root):
                continue
            # 覆盖 AALC 及安装目录内的附属进程（如 adb 服务），否则其可执行文件会被占用无法覆盖
            if not os.path.normcase(exe_path).startswith(install_root):
                continue
            try:
                if proc.info["name"] == "AALC.exe":
                    # 刚到达的计划任务需要时间写入队列并自行退出。
                    try:
                        proc.wait(timeout=5)
                        continue
                    except psutil.TimeoutExpired:
                        pass
                proc.terminate()
                try:
                    proc.wait(timeout=10)
                except psutil.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)
            except psutil.AccessDenied:
                print(f"无权限终止进程 PID: {proc.info['pid']}")
            except psutil.NoSuchProcess:
                print(f"进程 PID: {proc.info['pid']} 已退出")
        print("终止进程完成")

    def cleanup(self):
        """清理下载和解压的临时文件。"""
        print("开始清理...")
        self._cleanup_file(self.download_file_path, "下载文件")
        self._cleanup_tree(self.extract_folder_path, "提取目录")
        self._cleanup_file(self.changes_file_path, "变更清单文件")
        self._cleanup_file(self.pending_update_file_path, "待安装更新标记")
        print("清理完成")

    @staticmethod
    def _cleanup_file(path, label):
        if not path:
            return
        try:
            os.remove(path)
        except FileNotFoundError:
            print(f"{label}不存在，跳过")
        except Exception as e:
            print(f"清理{label}失败: {e}")

    @staticmethod
    def _cleanup_tree(path, label):
        if not path:
            return
        try:
            shutil.rmtree(path)
        except FileNotFoundError:
            print(f"{label}不存在，跳过")
        except Exception as e:
            print(f"清理{label}失败: {e}")

    def run(self, apply_mode=False, report_status=lambda *_: None):
        """运行更新流程。"""
        pending = Path(self.pending_update_file_path)
        can_restore = pending.is_file() and Path("AALC.exe").is_file()
        try:
            report_status(1, "正在校验并解压更新包…")
            self._check_cached_package()
            self._prepare_update_payload(apply_mode)
            report_status(2, "正在校验更新包…")
            self.validate_update_payload()
            if not apply_mode and self._handoff_to_new_updater():
                return
            report_status(3, "正在关闭 AALC…")
            self.terminate_processes()
            report_status(4, "正在安装更新…")
            can_restore = False
            self.cover_folder()
            report_status(5, "正在清理临时文件…")
            self.cleanup()
            report_status(6, "正在启动 AALC…")
            restart_app()
            print("更新完成，已启动 AALC")
        except Exception:
            # 取消或任何硬失败时清除自动安装标记（保留更新包），防止下次启动死循环。
            self._cleanup_file(self.pending_update_file_path, "待安装更新标记")
            # 尚未覆盖任何程序文件，可恢复原版并继续处理更新期间到达的任务。
            if can_restore and not pending.exists():
                try:
                    restart_app()
                except OSError:
                    traceback.print_exc()
            raise


def _rgb(r, g, b):
    return r | (g << 8) | (b << 16)


def _is_dark_theme(config_path=Path("config.yaml")):
    """优先读取 AALC 配置的 theme_mode，AUTO 或缺失时回退到 Windows 系统深浅色。"""
    try:
        text = Path(config_path).read_text(encoding="utf-8")
        match = re.search(r"^\s*theme_mode\s*:\s*['\"]?(DARK|LIGHT|AUTO)['\"]?", text, re.MULTILINE | re.IGNORECASE)
        if match:
            mode = match.group(1).upper()
            if mode == "DARK":
                return True
            if mode == "LIGHT":
                return False
    except OSError:
        pass

    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize",
        ) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return value == 0
    except OSError:
        return False


def _palette(dark):
    if dark:
        return {
            "bg": _rgb(0x20, 0x20, 0x20),
            "card_bg": _rgb(0x2B, 0x2B, 0x2B),
            "border": _rgb(0x3D, 0x3D, 0x3D),
            "text": _rgb(0xFF, 0xFF, 0xFF),
            "subtext": _rgb(0xB4, 0xB4, 0xB4),
            "error_text": _rgb(0xF2, 0xA4, 0xA4),
            "track": _rgb(0x3A, 0x3A, 0x3A),
            "accent": _rgb(0x9C, 0x08, 0x0B),
            "accent_hover": _rgb(0xB8, 0x18, 0x1B),
            "accent_pressed": _rgb(0x7E, 0x06, 0x09),
            "btn_sec": _rgb(0x32, 0x32, 0x32),
            "btn_sec_hover": _rgb(0x3E, 0x3E, 0x3E),
            "btn_sec_pressed": _rgb(0x27, 0x27, 0x27),
            "btn_pri_text": _rgb(0xFF, 0xFF, 0xFF),
        }
    return {
        "bg": _rgb(0xF9, 0xF9, 0xF9),
        "card_bg": _rgb(0xEF, 0xEF, 0xEF),
        "border": _rgb(0xD8, 0xD8, 0xD8),
        "text": _rgb(0x1A, 0x1A, 0x1A),
        "subtext": _rgb(0x5C, 0x5C, 0x5C),
        "error_text": _rgb(0x8C, 0x18, 0x1B),
        "track": _rgb(0xE0, 0xE0, 0xE0),
        "accent": _rgb(0x9C, 0x08, 0x0B),
        "accent_hover": _rgb(0x82, 0x06, 0x09),
        "accent_pressed": _rgb(0x68, 0x05, 0x07),
        "btn_sec": _rgb(0xFF, 0xFF, 0xFF),
        "btn_sec_hover": _rgb(0xF2, 0xF2, 0xF2),
        "btn_sec_pressed": _rgb(0xE6, 0xE6, 0xE6),
        "btn_pri_text": _rgb(0xFF, 0xFF, 0xFF),
    }


class _Win32UpdaterWindow:
    """零依赖 Win32 + DWM Fluent 风格更新窗口（进度与失败重试同窗切换）。"""

    _WM_DESTROY = 0x0002
    _WM_PAINT = 0x000F
    _WM_CLOSE = 0x0010
    _WM_ERASEBKGND = 0x0014
    _WM_SETCURSOR = 0x0020
    _WM_KEYDOWN = 0x0100
    _WM_MOUSEMOVE = 0x0200
    _WM_LBUTTONDOWN = 0x0201
    _WM_LBUTTONUP = 0x0202
    _WM_MOUSELEAVE = 0x02A3
    _WM_DPICHANGED = 0x02E0
    _WM_APP_STATUS = 0x8001
    _WM_APP_RETRY = 0x8002
    _WM_APP_DONE = 0x8003

    _WS_STYLE = 0x00C00000 | 0x00080000  # WS_OVERLAPPED | WS_CAPTION | WS_SYSMENU
    _SC_CLOSE = 0xF060
    _VK_RETURN = 0x0D
    _VK_ESCAPE = 0x1B
    _IDC_ARROW = 32512
    _IDC_HAND = 32649

    def __init__(self, *, dark=None, icon_path=Path("assets/logo/my_icon_256X256.ico")):
        self._init_win32_apis()
        self._dark = _is_dark_theme() if dark is None else dark
        self._colors = _palette(self._dark)
        self._icon_path = Path(icon_path)

        self._lock = threading.Lock()
        self._hwnd = None
        self._mode = "progress"
        self._step = 0
        self._total_steps = Updater.TOTAL_STEPS
        self._status_text = "正在准备更新…"
        self._prompt_heading = ""
        self._prompt_message = ""
        self._prompt_detail = ""
        self._left_label = ""
        self._right_label = ""
        self._on_left_action = None

        self._retry_event = None
        self._retry_result = False
        self._buttons = {}
        self._hover_btn = None
        self._pressed_btn = None
        self._tracking_leave = False
        self._hicon = None
        self._cursor_arrow = self._user32.LoadCursorW(None, ctypes.c_void_p(self._IDC_ARROW))
        self._cursor_hand = self._user32.LoadCursorW(None, ctypes.c_void_p(self._IDC_HAND))

    def _init_win32_apis(self):
        self._user32 = ctypes.windll.user32
        self._gdi32 = ctypes.windll.gdi32
        self._kernel32 = ctypes.windll.kernel32
        self._dwmapi = getattr(ctypes.windll, "dwmapi", None)

        self._WNDPROC = ctypes.WINFUNCTYPE(
            ctypes.c_ssize_t, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
        )

        class WNDCLASSEXW(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.UINT),
                ("style", wintypes.UINT),
                ("lpfnWndProc", self._WNDPROC),
                ("cbClsExtra", ctypes.c_int),
                ("cbWndExtra", ctypes.c_int),
                ("hInstance", wintypes.HINSTANCE),
                ("hIcon", wintypes.HICON),
                ("hCursor", wintypes.HANDLE),
                ("hbrBackground", wintypes.HBRUSH),
                ("lpszMenuName", wintypes.LPCWSTR),
                ("lpszClassName", wintypes.LPCWSTR),
                ("hIconSm", wintypes.HICON),
            ]

        class PAINTSTRUCT(ctypes.Structure):
            _fields_ = [
                ("hdc", wintypes.HDC),
                ("fErase", wintypes.BOOL),
                ("rcPaint", wintypes.RECT),
                ("fRestore", wintypes.BOOL),
                ("fIncUpdate", wintypes.BOOL),
                ("rgbReserved", ctypes.c_byte * 32),
            ]

        class TRACKMOUSEEVENT(ctypes.Structure):
            _fields_ = [
                ("cbSize", wintypes.DWORD),
                ("dwFlags", wintypes.DWORD),
                ("hwndTrack", wintypes.HWND),
                ("dwHoverTime", wintypes.DWORD),
            ]

        self._WNDCLASSEXW = WNDCLASSEXW
        self._PAINTSTRUCT = PAINTSTRUCT
        self._TRACKMOUSEEVENT = TRACKMOUSEEVENT

        u = self._user32
        g = self._gdi32
        k = self._kernel32
        p_rect = ctypes.POINTER(wintypes.RECT)
        c_int = ctypes.c_int

        def bind(dll, specs):
            for name, restype, argtypes in specs:
                fn = getattr(dll, name)
                fn.restype = restype
                fn.argtypes = argtypes

        bind(k, [("GetModuleHandleW", wintypes.HMODULE, [wintypes.LPCWSTR])])
        bind(u, [
            ("DefWindowProcW", ctypes.c_ssize_t, [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]),
            ("RegisterClassExW", wintypes.ATOM, [ctypes.POINTER(WNDCLASSEXW)]),
            ("UnregisterClassW", wintypes.BOOL, [wintypes.LPCWSTR, wintypes.HINSTANCE]),
            ("CreateWindowExW", wintypes.HWND, [
                wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD,
                c_int, c_int, c_int, c_int, wintypes.HWND, wintypes.HMENU, wintypes.HINSTANCE, wintypes.LPVOID,
            ]),
            ("DestroyWindow", wintypes.BOOL, [wintypes.HWND]),
            ("ShowWindow", wintypes.BOOL, [wintypes.HWND, c_int]),
            ("UpdateWindow", wintypes.BOOL, [wintypes.HWND]),
            ("SetWindowTextW", wintypes.BOOL, [wintypes.HWND, wintypes.LPCWSTR]),
            ("GetWindowRect", wintypes.BOOL, [wintypes.HWND, p_rect]),
            ("GetClientRect", wintypes.BOOL, [wintypes.HWND, p_rect]),
            ("SetWindowPos", wintypes.BOOL, [wintypes.HWND, wintypes.HWND, c_int, c_int, c_int, c_int, wintypes.UINT]),
            ("AdjustWindowRectEx", wintypes.BOOL, [p_rect, wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]),
            ("InvalidateRect", wintypes.BOOL, [wintypes.HWND, p_rect, wintypes.BOOL]),
            ("PostMessageW", wintypes.BOOL, [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]),
            ("GetMessageW", wintypes.BOOL, [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]),
            ("TranslateMessage", wintypes.BOOL, [ctypes.POINTER(wintypes.MSG)]),
            ("DispatchMessageW", ctypes.c_ssize_t, [ctypes.POINTER(wintypes.MSG)]),
            ("PostQuitMessage", None, [c_int]),
            ("GetSystemMenu", wintypes.HMENU, [wintypes.HWND, wintypes.BOOL]),
            ("EnableMenuItem", wintypes.BOOL, [wintypes.HMENU, wintypes.UINT, wintypes.UINT]),
            ("BeginPaint", wintypes.HDC, [wintypes.HWND, ctypes.POINTER(PAINTSTRUCT)]),
            ("EndPaint", wintypes.BOOL, [wintypes.HWND, ctypes.POINTER(PAINTSTRUCT)]),
            ("FillRect", c_int, [wintypes.HDC, p_rect, wintypes.HBRUSH]),
            ("DrawTextW", c_int, [wintypes.HDC, wintypes.LPCWSTR, c_int, p_rect, wintypes.UINT]),
            ("LoadImageW", wintypes.HANDLE, [wintypes.HINSTANCE, wintypes.LPCWSTR, wintypes.UINT, c_int, c_int, wintypes.UINT]),
            ("DestroyIcon", wintypes.BOOL, [wintypes.HICON]),
            ("LoadCursorW", wintypes.HANDLE, [wintypes.HINSTANCE, ctypes.c_void_p]),
            ("SetCursor", wintypes.HANDLE, [wintypes.HANDLE]),
            ("SetCapture", wintypes.HWND, [wintypes.HWND]),
            ("ReleaseCapture", wintypes.BOOL, []),
            ("TrackMouseEvent", wintypes.BOOL, [ctypes.POINTER(TRACKMOUSEEVENT)]),
            ("GetSystemMetrics", c_int, [c_int]),
        ])
        bind(g, [
            ("CreateCompatibleDC", wintypes.HDC, [wintypes.HDC]),
            ("DeleteDC", wintypes.BOOL, [wintypes.HDC]),
            ("CreateCompatibleBitmap", wintypes.HBITMAP, [wintypes.HDC, c_int, c_int]),
            ("BitBlt", wintypes.BOOL, [wintypes.HDC, c_int, c_int, c_int, c_int, wintypes.HDC, c_int, c_int, wintypes.DWORD]),
            ("CreateSolidBrush", wintypes.HBRUSH, [wintypes.COLORREF]),
            ("CreatePen", wintypes.HPEN, [c_int, c_int, wintypes.COLORREF]),
            ("CreateFontW", wintypes.HFONT, [
                c_int, c_int, c_int, c_int, c_int, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD,
                wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.DWORD, wintypes.LPCWSTR,
            ]),
            ("SelectObject", wintypes.HGDIOBJ, [wintypes.HDC, wintypes.HGDIOBJ]),
            ("DeleteObject", wintypes.BOOL, [wintypes.HGDIOBJ]),
            ("GetStockObject", wintypes.HGDIOBJ, [c_int]),
            ("SetBkMode", c_int, [wintypes.HDC, c_int]),
            ("SetTextColor", wintypes.COLORREF, [wintypes.HDC, wintypes.COLORREF]),
            ("RoundRect", wintypes.BOOL, [wintypes.HDC, c_int, c_int, c_int, c_int, c_int, c_int]),
        ])

    def _enable_dpi_awareness(self):
        try:
            self._user32.SetProcessDpiAwarenessContext.argtypes = [ctypes.c_void_p]
            self._user32.SetProcessDpiAwarenessContext.restype = wintypes.BOOL
            self._user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4))
        except (AttributeError, OSError):
            try:
                self._user32.SetProcessDPIAware()
            except (AttributeError, OSError):
                pass

    def _get_dpi(self):
        try:
            if self._hwnd:
                fn = self._user32.GetDpiForWindow
                fn.argtypes = [wintypes.HWND]
                fn.restype = wintypes.UINT
                return int(fn(self._hwnd)) or 96
            fn = self._user32.GetDpiForSystem
            fn.argtypes = []
            fn.restype = wintypes.UINT
            return int(fn()) or 96
        except (AttributeError, OSError):
            return 96

    def _outer_size(self, client_w, client_h, dpi):
        scale = dpi / 96.0
        rect = wintypes.RECT(0, 0, int(round(client_w * scale)), int(round(client_h * scale)))
        try:
            self._user32.AdjustWindowRectExForDpi.argtypes = [
                ctypes.POINTER(wintypes.RECT), wintypes.DWORD, wintypes.BOOL, wintypes.DWORD, wintypes.UINT
            ]
            self._user32.AdjustWindowRectExForDpi.restype = wintypes.BOOL
            self._user32.AdjustWindowRectExForDpi(ctypes.byref(rect), self._WS_STYLE, False, 0, dpi)
        except (AttributeError, OSError):
            self._user32.AdjustWindowRectEx(ctypes.byref(rect), self._WS_STYLE, False, 0)
        return rect.right - rect.left, rect.bottom - rect.top

    def _apply_dwm_style(self, hwnd):
        if self._dwmapi is None:
            return
        try:
            self._dwmapi.DwmSetWindowAttribute.argtypes = [wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD]
            self._dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long
            dark_val = ctypes.c_int(1 if self._dark else 0)
            # DWMWA_USE_IMMERSIVE_DARK_MODE (Win10 2004+ / Win11)
            self._dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(dark_val), 4)
            # DWMWA_CAPTION_COLOR (Win11 22000+)：标题栏与窗口底色融合
            cap_val = ctypes.c_int(self._colors["bg"])
            self._dwmapi.DwmSetWindowAttribute(hwnd, 35, ctypes.byref(cap_val), 4)
        except (AttributeError, OSError):
            pass

    def _set_close_enabled(self, enabled):
        hmenu = self._user32.GetSystemMenu(self._hwnd, False)
        if hmenu:
            flag = 0x0000 if enabled else 0x0001  # MF_ENABLED / MF_GRAYED
            self._user32.EnableMenuItem(hmenu, self._SC_CLOSE, flag)

    def _target_client_size(self):
        if self._mode == "progress":
            return 480, 128
        return 500, 224

    def _resize_centered(self):
        cw, ch = self._target_client_size()
        ow, oh = self._outer_size(cw, ch, self._get_dpi())
        cur = wintypes.RECT()
        self._user32.GetWindowRect(self._hwnd, ctypes.byref(cur))
        cx = (cur.left + cur.right) // 2
        cy = (cur.top + cur.bottom) // 2
        self._user32.SetWindowPos(self._hwnd, None, cx - ow // 2, cy - oh // 2, ow, oh, 0x0014)

    def report_status(self, step, text):
        with self._lock:
            self._step = step
            self._status_text = text
            hwnd = self._hwnd
        if hwnd:
            self._user32.PostMessageW(hwnd, self._WM_APP_STATUS, 0, 0)

    def ask_retry(self, message, error):
        done = threading.Event()
        with self._lock:
            self._prompt_heading = "更新遇到问题"
            self._prompt_message = message
            self._prompt_detail = error
            self._left_label = "取消"
            self._right_label = "重试"
            self._retry_event = done
            self._retry_result = False
            hwnd = self._hwnd
        if not hwnd:
            return False
        self._user32.PostMessageW(hwnd, self._WM_APP_RETRY, 0, 0)
        done.wait()
        return self._retry_result

    def _finish_retry(self, accepted):
        with self._lock:
            event = self._retry_event
            self._retry_event = None
            self._retry_result = accepted
        if accepted:
            self._mode = "progress"
            self._buttons.clear()
            self._hover_btn = None
            self._pressed_btn = None
            self._user32.SetWindowTextW(self._hwnd, "AALC 更新")
            self._set_close_enabled(False)
            self._resize_centered()
            self._user32.InvalidateRect(self._hwnd, None, False)
        if event is not None:
            event.set()

    def _hit_button(self, x, y):
        for name, (x1, y1, x2, y2) in self._buttons.items():
            if x1 <= x <= x2 and y1 <= y <= y2:
                return name
        return None

    def _handle_button_click(self, name):
        if self._mode == "retry":
            self._finish_retry(name == "right")
        elif self._mode == "error":
            if name == "left" and callable(self._on_left_action):
                self._on_left_action()
            elif name == "right":
                self._user32.DestroyWindow(self._hwnd)

    def _paint(self, hwnd):
        ps = self._PAINTSTRUCT()
        hdc = self._user32.BeginPaint(hwnd, ctypes.byref(ps))
        rc = wintypes.RECT()
        self._user32.GetClientRect(hwnd, ctypes.byref(rc))
        w, h = max(1, rc.right - rc.left), max(1, rc.bottom - rc.top)

        mem_dc = self._gdi32.CreateCompatibleDC(hdc)
        bmp = self._gdi32.CreateCompatibleBitmap(hdc, w, h)
        old_bmp = self._gdi32.SelectObject(mem_dc, bmp)
        try:
            self._draw_content(mem_dc, rc)
            self._gdi32.BitBlt(hdc, 0, 0, w, h, mem_dc, 0, 0, 0x00CC0020)  # SRCCOPY
        finally:
            self._gdi32.SelectObject(mem_dc, old_bmp)
            self._gdi32.DeleteObject(bmp)
            self._gdi32.DeleteDC(mem_dc)
            self._user32.EndPaint(hwnd, ctypes.byref(ps))

    def _draw_content(self, hdc, rc):
        g = self._gdi32
        u = self._user32
        c = self._colors
        s = self._get_dpi() / 96.0

        def px(v):
            return int(round(v * s))

        bg_br = g.CreateSolidBrush(c["bg"])
        u.FillRect(hdc, ctypes.byref(rc), bg_br)
        g.DeleteObject(bg_br)
        g.SetBkMode(hdc, 1)  # TRANSPARENT

        f_title = g.CreateFontW(-px(18), 0, 0, 0, 600, 0, 0, 0, 1, 0, 0, 5, 0, "Microsoft YaHei UI")
        f_body = g.CreateFontW(-px(13), 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 5, 0, "Microsoft YaHei UI")
        f_code = g.CreateFontW(-px(12), 0, 0, 0, 400, 0, 0, 0, 1, 0, 0, 5, 0, "Consolas")
        old_font = g.SelectObject(hdc, f_title)
        try:
            if self._mode == "progress":
                self._buttons.clear()
                with self._lock:
                    step = self._step
                    total = self._total_steps
                    status_text = self._status_text

                g.SetTextColor(hdc, c["text"])
                r_title = wintypes.RECT(px(28), px(20), rc.right - px(28), px(52))
                u.DrawTextW(hdc, status_text, -1, ctypes.byref(r_title), 0x0020 | 0x8000)

                subtitle = f"步骤 {step} / {total} · 更新完成后将自动重启 AALC" if step > 0 else "正在初始化更新环境，请稍候…"
                g.SelectObject(hdc, f_body)
                g.SetTextColor(hdc, c["subtext"])
                r_sub = wintypes.RECT(px(28), px(54), rc.right - px(28), px(78))
                u.DrawTextW(hdc, subtitle, -1, ctypes.byref(r_sub), 0x0020 | 0x8000)

                bx1, by1, bx2, by2 = px(28), px(94), rc.right - px(28), px(102)
                rad = px(8)
                null_pen = g.GetStockObject(8)
                old_pen = g.SelectObject(hdc, null_pen)
                tr_br = g.CreateSolidBrush(c["track"])
                old_br = g.SelectObject(hdc, tr_br)
                g.RoundRect(hdc, bx1, by1, bx2, by2, rad, rad)
                g.DeleteObject(tr_br)

                if step > 0 and total > 0:
                    ratio = min(1.0, max(0.0, step / total))
                    fill_x2 = max(bx1 + px(12), bx1 + int(round((bx2 - bx1) * ratio)))
                    ac_br = g.CreateSolidBrush(c["accent"])
                    g.SelectObject(hdc, ac_br)
                    g.RoundRect(hdc, bx1, by1, fill_x2, by2, rad, rad)
                    g.DeleteObject(ac_br)
                g.SelectObject(hdc, old_br)
                g.SelectObject(hdc, old_pen)
                return

            with self._lock:
                heading = self._prompt_heading
                message = self._prompt_message
                detail = self._prompt_detail
                left_label = self._left_label
                right_label = self._right_label

            g.SetTextColor(hdc, c["text"])
            r_title = wintypes.RECT(px(24), px(16), rc.right - px(24), px(46))
            u.DrawTextW(hdc, heading, -1, ctypes.byref(r_title), 0x0020 | 0x8000)

            g.SelectObject(hdc, f_body)
            g.SetTextColor(hdc, c["subtext"])
            r_msg = wintypes.RECT(px(24), px(48), rc.right - px(24), px(92))
            u.DrawTextW(hdc, message, -1, ctypes.byref(r_msg), 0x0010 | 0x2000 | 0x8000)

            pen_border = g.CreatePen(0, max(1, px(1)), c["border"])
            br_card = g.CreateSolidBrush(c["card_bg"])
            old_pen = g.SelectObject(hdc, pen_border)
            old_br = g.SelectObject(hdc, br_card)
            g.RoundRect(hdc, px(24), px(96), rc.right - px(24), px(152), px(10), px(10))
            g.DeleteObject(br_card)

            g.SelectObject(hdc, f_code)
            g.SetTextColor(hdc, c["error_text"])
            r_detail = wintypes.RECT(px(36), px(104), rc.right - px(36), px(144))
            u.DrawTextW(hdc, detail, -1, ctypes.byref(r_detail), 0x0010 | 0x2000 | 0x8000)

            btn_h = px(34)
            btn_y1 = rc.bottom - px(52)
            btn_y2 = btn_y1 + btn_h
            gap = px(12)
            btn_w = (rc.right - px(48) - gap) // 2
            l_rect = (px(24), btn_y1, px(24) + btn_w, btn_y2)
            r_rect = (l_rect[2] + gap, btn_y1, rc.right - px(24), btn_y2)
            self._buttons = {"left": l_rect, "right": r_rect}

            g.SelectObject(hdc, f_body)
            # 左侧次要按钮（取消 / 打开日志）
            if self._pressed_btn == "left":
                l_col = c["btn_sec_pressed"]
            elif self._hover_btn == "left":
                l_col = c["btn_sec_hover"]
            else:
                l_col = c["btn_sec"]
            br_sec = g.CreateSolidBrush(l_col)
            g.SelectObject(hdc, pen_border)
            g.SelectObject(hdc, br_sec)
            g.RoundRect(hdc, l_rect[0], l_rect[1], l_rect[2], l_rect[3], px(8), px(8))
            g.DeleteObject(br_sec)
            g.SetTextColor(hdc, c["text"])
            u.DrawTextW(hdc, left_label, -1, ctypes.byref(wintypes.RECT(*l_rect)), 0x0025)

            # 右侧主按钮（重试 / 确定，使用 AALC 主题红 #9c080b）
            if self._pressed_btn == "right":
                r_col = c["accent_pressed"]
            elif self._hover_btn == "right":
                r_col = c["accent_hover"]
            else:
                r_col = c["accent"]
            br_pri = g.CreateSolidBrush(r_col)
            g.SelectObject(hdc, g.GetStockObject(8))
            g.SelectObject(hdc, br_pri)
            g.RoundRect(hdc, r_rect[0], r_rect[1], r_rect[2], r_rect[3], px(8), px(8))
            g.DeleteObject(br_pri)
            g.SetTextColor(hdc, c["btn_pri_text"])
            u.DrawTextW(hdc, right_label, -1, ctypes.byref(wintypes.RECT(*r_rect)), 0x0025)

            g.SelectObject(hdc, old_br)
            g.SelectObject(hdc, old_pen)
            g.DeleteObject(pen_border)
        finally:
            g.SelectObject(hdc, old_font)
            g.DeleteObject(f_title)
            g.DeleteObject(f_body)
            g.DeleteObject(f_code)

    def _wndproc(self, hwnd, msg, wparam, lparam):
        if msg == self._WM_ERASEBKGND:
            return 1
        if msg == self._WM_PAINT:
            self._paint(hwnd)
            return 0
        if msg == self._WM_CLOSE:
            if self._mode == "progress":
                # 安装开始后不能通过关窗中断文件覆盖。
                return 0
            if self._mode == "retry":
                self._finish_retry(False)
                return 0
            self._user32.DestroyWindow(hwnd)
            return 0
        if msg == self._WM_APP_STATUS:
            self._user32.InvalidateRect(hwnd, None, False)
            return 0
        if msg == self._WM_APP_RETRY:
            self._mode = "retry"
            self._hover_btn = None
            self._pressed_btn = None
            self._user32.SetWindowTextW(hwnd, "AALC 更新失败")
            self._set_close_enabled(True)
            self._resize_centered()
            self._user32.InvalidateRect(hwnd, None, False)
            return 0
        if msg == self._WM_APP_DONE:
            self._user32.DestroyWindow(hwnd)
            return 0
        if msg == self._WM_DPICHANGED:
            suggested = ctypes.cast(lparam, ctypes.POINTER(wintypes.RECT)).contents
            self._user32.SetWindowPos(
                hwnd,
                None,
                suggested.left,
                suggested.top,
                suggested.right - suggested.left,
                suggested.bottom - suggested.top,
                0x0014,
            )
            self._user32.InvalidateRect(hwnd, None, False)
            return 0
        if msg == self._WM_SETCURSOR and (lparam & 0xFFFF) == 1:
            self._user32.SetCursor(self._cursor_hand if self._hover_btn else self._cursor_arrow)
            return 1
        if msg == self._WM_MOUSEMOVE:
            if not self._tracking_leave:
                tme = self._TRACKMOUSEEVENT(ctypes.sizeof(self._TRACKMOUSEEVENT), 0x0002, hwnd, 0)
                self._user32.TrackMouseEvent(ctypes.byref(tme))
                self._tracking_leave = True
            x = ctypes.c_short(lparam & 0xFFFF).value
            y = ctypes.c_short((lparam >> 16) & 0xFFFF).value
            hit = self._hit_button(x, y)
            if hit != self._hover_btn:
                self._hover_btn = hit
                self._user32.InvalidateRect(hwnd, None, False)
            return 0
        if msg == self._WM_MOUSELEAVE:
            self._tracking_leave = False
            if self._hover_btn is not None:
                self._hover_btn = None
                self._user32.InvalidateRect(hwnd, None, False)
            return 0
        if msg == self._WM_LBUTTONDOWN:
            x = ctypes.c_short(lparam & 0xFFFF).value
            y = ctypes.c_short((lparam >> 16) & 0xFFFF).value
            hit = self._hit_button(x, y)
            if hit is not None:
                self._pressed_btn = hit
                self._user32.SetCapture(hwnd)
                self._user32.InvalidateRect(hwnd, None, False)
            return 0
        if msg == self._WM_LBUTTONUP:
            if self._pressed_btn is not None:
                pressed = self._pressed_btn
                self._pressed_btn = None
                self._user32.ReleaseCapture()
                x = ctypes.c_short(lparam & 0xFFFF).value
                y = ctypes.c_short((lparam >> 16) & 0xFFFF).value
                self._user32.InvalidateRect(hwnd, None, False)
                if self._hit_button(x, y) == pressed:
                    self._handle_button_click(pressed)
            return 0
        if msg == self._WM_KEYDOWN:
            if wparam == self._VK_RETURN and self._mode in ("retry", "error"):
                self._handle_button_click("right")
                return 0
            if wparam == self._VK_ESCAPE:
                if self._mode == "retry":
                    self._finish_retry(False)
                    return 0
                if self._mode == "error":
                    self._user32.DestroyWindow(hwnd)
                    return 0
        if msg == self._WM_DESTROY:
            with self._lock:
                self._hwnd = None
                event = self._retry_event
                self._retry_event = None
                self._retry_result = False
            if event is not None:
                event.set()
            self._user32.PostQuitMessage(0)
            return 0
        return self._user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    def run(self, *, title, initial_mode="progress", worker_fn=None):
        self._enable_dpi_awareness()
        self._mode = initial_mode

        hinst = self._kernel32.GetModuleHandleW(None)
        if self._icon_path.is_file():
            self._hicon = self._user32.LoadImageW(None, str(self._icon_path), 1, 32, 32, 0x0010)

        cls_name = f"AALCUpdaterWindow_{id(self)}"
        proc_ref = self._WNDPROC(self._wndproc)
        wc = self._WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(self._WNDCLASSEXW)
        wc.style = 0x0003  # CS_HREDRAW | CS_VREDRAW
        wc.lpfnWndProc = proc_ref
        wc.hInstance = hinst
        wc.hIcon = self._hicon
        wc.hIconSm = self._hicon
        wc.hCursor = self._cursor_arrow
        wc.lpszClassName = cls_name
        self._user32.RegisterClassExW(ctypes.byref(wc))

        worker = None
        worker_error = [None]
        try:
            cw, ch = self._target_client_size()
            ow, oh = self._outer_size(cw, ch, self._get_dpi())
            sx = (self._user32.GetSystemMetrics(0) - ow) // 2
            sy = (self._user32.GetSystemMetrics(1) - oh) // 2
            hwnd = self._user32.CreateWindowExW(
                0, cls_name, title, self._WS_STYLE, sx, sy, ow, oh, None, None, hinst, None
            )
            with self._lock:
                self._hwnd = hwnd
            self._apply_dwm_style(hwnd)
            self._set_close_enabled(initial_mode != "progress")
            self._user32.ShowWindow(hwnd, 5)
            self._user32.UpdateWindow(hwnd)

            if worker_fn is not None:
                def _run_worker():
                    try:
                        worker_fn(self)
                    except Exception as exc:
                        worker_error[0] = exc
                    finally:
                        with self._lock:
                            target = self._hwnd
                        if target:
                            self._user32.PostMessageW(target, self._WM_APP_DONE, 0, 0)

                worker = threading.Thread(target=_run_worker, daemon=True)
                worker.start()

            msg = wintypes.MSG()
            while self._user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
                self._user32.TranslateMessage(ctypes.byref(msg))
                self._user32.DispatchMessageW(ctypes.byref(msg))
        finally:
            if worker is not None:
                worker.join()
            self._user32.UnregisterClassW(cls_name, hinst)
            if self._hicon:
                self._user32.DestroyIcon(self._hicon)
                self._hicon = None

        if worker_error[0] is not None:
            raise worker_error[0]


def run_with_progress(file_name, apply_mode):
    window = _Win32UpdaterWindow()
    window.run(
        title="AALC 更新",
        initial_mode="progress",
        worker_fn=lambda ui: Updater(file_name, ask_retry=ui.ask_retry).run(
            apply_mode=apply_mode, report_status=ui.report_status
        ),
    )


def show_update_error(exc):
    log_path = Path("update_temp/updater.log").resolve()

    def _open_log():
        try:
            os.startfile(str(log_path))
        except OSError:
            pass

    window = _Win32UpdaterWindow()
    window._prompt_heading = "更新失败"
    window._prompt_message = str(exc) or type(exc).__name__
    window._prompt_detail = f"日志位置：{log_path}"
    window._left_label = "打开日志"
    window._right_label = "确定"
    window._on_left_action = _open_log
    window.run(title="AALC 更新失败", initial_mode="error")


def check_temp_dir_and_run():
    """检查临时目录并运行更新程序。"""
    if not getattr(sys, "frozen", False):
        print("更新程序只支持打包成exe后运行")
        sys.exit(1)

    temp_path = os.path.abspath("./update_temp")
    file_path = sys.argv[0]
    destination_path = os.path.join(temp_path, os.path.basename(file_path))

    if file_path != destination_path:
        if os.path.exists("./Update.exe"):
            os.remove("./Update.exe")
        os.makedirs(temp_path, exist_ok=True)
        shutil.copy(file_path, destination_path)
        args = [destination_path] + sys.argv[1:]
        with launch_guard():
            launch_updater(args, handoff=True)
        sys.exit(0)

    apply_mode = len(sys.argv) >= 3 and sys.argv[1] == "--apply-update"
    if apply_mode:
        file_name = sys.argv[2]
    else:
        file_name = sys.argv[1] if len(sys.argv) == 2 else None

    run_with_progress(file_name, apply_mode)


if __name__ == "__main__":
    log_path = Path("update_temp/updater.log")
    log_path.parent.mkdir(exist_ok=True)
    with log_path.open("a", encoding="utf-8", buffering=1) as stream, redirect_stdout(stream), redirect_stderr(stream):
        try:
            check_temp_dir_and_run()
        except UpdateCancelled:
            # 保留更新包供手动安装，但清除自动安装标记，避免下次启动循环弹出更新器。
            print("用户已取消更新")
            sys.exit(1)
        except Exception as exc:
            # 硬失败同样清除自动安装标记（保留安装包），避免下次启动反复进入失败更新器。
            # 引导阶段出错还未进入 Updater.run，需在这里收尾。
            Updater._cleanup_file("update_temp/pending_update.json", "待安装更新标记")
            traceback.print_exc()
            show_update_error(exc)
            sys.exit(1)
