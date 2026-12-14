"""
Windows 本机游戏客户端后端。

包装现有的 `module/game_and_screen`（窗口与进程）、`module/automation`（Win32 截图与键鼠输入）
和 DXGI HDR 检测。Windows 专属依赖全部在方法内导入，其他平台导入本模块不会失败。
"""

import json
from time import sleep, time
from typing import TYPE_CHECKING, Any

from module.logger import log
from module.system.shell import run_command

from .backend import BackendCapabilities, GameBackend
from .registry import BackendSpec

if TYPE_CHECKING:
    from PIL.Image import Image

    from module.automation.input_handlers import AbstractInput

WIN32_CAPABILITIES = BackendCapabilities(
    backend_id="win32",
    display_name="Windows 游戏客户端",
    platforms=frozenset({"windows"}),
    is_emulator=False,
    swipe_profile="window",
    supports_window_resize=True,
    supports_hdr_check=True,
    supports_render_scale_check=True,
)

_RENDER_SCALE_KEY = r"Software\ProjectMoon\LimbusCompany"
_RENDER_SCALE_VALUE = "LocalSave.LocalGameOptionData_h467498167"
# 结束游戏后先等 Steam 和进程收尾，再轮询确认进程消失
_STOP_SETTLE_SECONDS = 10
_STOP_WAIT_TIMEOUT = 30
# 一分钟内被要求启动一个仍在运行的游戏超过 5 次，视为游戏卡住，先关掉再启动
_RESTART_WINDOW_SECONDS = 60
_MAX_STARTS_WHILE_RUNNING = 5


class Win32Backend(GameBackend):
    """
    通过 Win32 窗口句柄操作本机 Limbus Company 客户端。
    """

    capabilities = WIN32_CAPABILITIES

    def __init__(self, cfg: Any) -> None:
        self._cfg = cfg
        # 缓存上次找到的游戏 PID，加快 is_game_running 的轮询
        self._game_pid: int | None = None
        self._running_starts_since: float | None = None
        self._running_starts = 0

    def connect(self) -> None:
        pass

    def cleanup(self) -> None:
        pass

    def is_connected(self) -> bool:
        return True

    def start_game(self) -> None:
        from module.game_and_screen import game_process, screen

        if game_process.check_game_alive():
            now = time()
            if self._running_starts_since is None or now - self._running_starts_since > _RESTART_WINDOW_SECONDS:
                self._running_starts_since = now
                self._running_starts = 0
            else:
                self._running_starts += 1
            if self._running_starts > _MAX_STARTS_WHILE_RUNNING:
                self._running_starts = 0
                self.stop_game()
        game_process.start_game()
        while not screen.init_handle():
            sleep(10)

    def stop_game(self) -> bool:
        from module.game_and_screen import screen

        if not self.is_game_running():
            return False
        hwnd = screen.handle.hwnd
        killed = False
        if hwnd:
            import win32process

            _, pid = win32process.GetWindowThreadProcessId(hwnd)
            killed = run_command(["taskkill", "/F", "/PID", str(pid)]) == 0
        if not killed:
            run_command(["taskkill", "/F", "/IM", self._cfg.game_process_name])
        sleep(_STOP_SETTLE_SECONDS)
        wait_start = time()
        # 仅当遍历后找不到任何游戏进程时，才认为游戏已退出
        while self._find_game_pid() is not None:
            if time() - wait_start > _STOP_WAIT_TIMEOUT:
                log.warning(f"等待游戏进程退出超时({_STOP_WAIT_TIMEOUT}s)，继续后续流程")
                break
            sleep(1)
        return True

    def is_game_running(self) -> bool:
        import psutil

        if self._game_pid is not None:
            try:
                if self._cfg.game_process_name in psutil.Process(self._game_pid).name():
                    return True
            except (psutil.NoSuchProcess, psutil.AccessDenied):
                pass
        self._game_pid = self._find_game_pid()
        return self._game_pid is not None

    def _find_game_pid(self) -> int | None:
        import psutil

        name = self._cfg.game_process_name
        for proc in psutil.process_iter(["name"]):
            try:
                if name in (proc.info["name"] or ""):
                    return proc.pid
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
        return None

    def create_input_handler(self) -> "AbstractInput":
        from module.automation.input_handlers.input import BackgroundInput, Input, WindowMoveInput

        input_type = self._cfg.win_input_type
        if input_type == "foreground":
            log.debug("使用前台点击模块")
            return Input()
        if input_type == "window_move":
            log.debug("使用基于窗口移动的后台点击模块")
            return WindowMoveInput()
        log.debug("使用后台点击模块")
        return BackgroundInput()

    def capture_screenshot(self, gray: bool = True) -> "Image | None":
        from module.automation.screenshot import background_screenshot, take_screenshot_gdi, take_screenshot_pyautogui
        from module.game_and_screen import screen

        background = self._cfg.background_click
        # 将窗口移动到屏幕可见区域，确保获取到完整的内容
        screen.handle.bring_window_into_view(not background)
        if background:
            try:
                return background_screenshot(gray)
            except Exception as e:
                log.debug(f"后台截图报错 {type(e).__name__}: {e}")
                return None
        try:
            return take_screenshot_gdi(gray)
        except Exception as e:
            log.debug(f"GDI截图失败，尝试使用pyautogui截图，错误信息：{e}")
        try:
            return take_screenshot_pyautogui(gray)
        except Exception as e:
            log.debug(f"pyautogui截图失败，错误信息：{e}")
            return None

    def prepare_window(self) -> None:
        from module.game_and_screen import screen

        if self._cfg.set_windows:
            screen.set_win()

    def reset_window(self, activate: bool = False) -> None:
        from module.game_and_screen import screen

        if self._cfg.set_reduce_miscontact:
            screen.reset_win(activate=activate)

    def unpin_window(self) -> None:
        import win32con
        import win32gui

        from module.game_and_screen import screen

        hwnd = screen.handle.hwnd
        if hwnd == 0 or not win32gui.IsWindow(hwnd):
            log.debug("跳过取消窗口置顶：未获取到有效游戏窗口句柄")
            return
        win32gui.SetWindowPos(hwnd, win32con.HWND_NOTOPMOST, 0, 0, 0, 0, win32con.SWP_NOMOVE | win32con.SWP_NOSIZE)

    def focus_window(self) -> bool:
        import pywintypes

        from module.game_and_screen import screen

        try:
            screen.handle.setForeground()
        except pywintypes.error:
            return False
        return True

    def get_window_id(self) -> int | None:
        from module.game_and_screen import screen

        return screen.handle.hwnd or None

    def is_hdr_enabled(self) -> bool:
        import win32api
        import win32con

        from module.game_and_screen import screen
        from module.game_and_screen.hdr import get_monitor_hdr_info

        hwnd = screen.handle.hwnd
        if not hwnd:
            log.warning("游戏窗口句柄无效，跳过 HDR 检测")
            return False
        try:
            hmonitor = win32api.MonitorFromWindow(hwnd, win32con.MONITOR_DEFAULTTONEAREST)
            info = get_monitor_hdr_info(int(hmonitor))
        except Exception as exc:
            log.warning(f"检测游戏显示器 HDR 状态失败: {exc}")
            return False
        return info is not None and info.hdr_enabled

    def get_rendering_scale(self) -> int | None:
        import winreg

        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _RENDER_SCALE_KEY, 0, winreg.KEY_READ) as key:
                raw_data, reg_type = winreg.QueryValueEx(key, _RENDER_SCALE_VALUE)
            if reg_type != winreg.REG_BINARY:
                log.debug(f"游戏设置注册表值类型为 {reg_type}，预期为 REG_BINARY")
                return None
            game_config = json.loads(raw_data.rstrip(b"\x00").decode("utf-8"))
            return game_config.get("_renderingScale")
        except FileNotFoundError:
            log.debug(rf"游戏设置注册表路径不存在: HKEY_CURRENT_USER\{_RENDER_SCALE_KEY}")
        except PermissionError:
            log.debug("读取游戏设置注册表时权限不足")
        except Exception as e:
            log.debug(f"读取游戏渲染比例失败: {e}")
        return None


WIN32_SPEC = BackendSpec(capabilities=WIN32_CAPABILITIES, factory=Win32Backend, simulator_type=None)
