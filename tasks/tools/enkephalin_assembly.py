from __future__ import annotations

from threading import Event
from time import monotonic
from typing import Callable

from module.automation import auto
from module.config import cfg
from module.game_and_screen import screen
from module.logger import log
from module.my_error.my_error import EnkephalinStallError, userStopError
from tasks.base.back_init_menu import back_init_menu
from tasks.base.make_enkephalin_module import (
    get_current_enkephalin,
    get_the_timing,
    make_enkephalin_module,
)
from tasks.base.retry import kill_game
from utils.os_flags import IS_WINDOWS
from utils.path_manager import path_manager

if IS_WINDOWS:
    import win32con
    import win32gui


class ProductionRunner:
    """自动换饼小工具的无头执行器。"""

    def __init__(self, *, kill_game_enabled: bool = False):
        self.kill_game_enabled = kill_game_enabled
        self.stop_event = Event()
        self._init_retry_count = 0
        self._last_back_init_restart_time = 0.0

    @property
    def production_running(self) -> bool:
        return not self.stop_event.is_set()

    def stop(self) -> None:
        self.stop_event.set()

    def run(
        self,
        *,
        on_initialized: Callable[[], None] | None = None,
        on_error: Callable[[str], None] | None = None,
        on_waiting: Callable[[int, int, int], None] | None = None,
    ) -> None:
        while self.production_running:
            try:
                from tasks.base.script_task_scheme import init_game

                init_game()
                self._init_retry_count = 0
                self._set_win(on_error)
                path_manager.initialize_paths(reset_eliminations=False)
                auto.clear_img_cache()
                if on_initialized is not None:
                    on_initialized()
            except userStopError:
                return
            except Exception as e:
                if not cfg.simulator and self._is_set_window_access_denied(e):
                    self._init_retry_count += 1
                    if self._init_retry_count <= 8:
                        wait_seconds = min(2 * self._init_retry_count, 10)
                        msg = f"游戏窗口尚未就绪，{wait_seconds}秒后重试初始化 ({self._init_retry_count}/8)"
                        log.warning(
                            f"init_game 遇到 SetWindowPos 拒绝访问，等待{wait_seconds}秒重试"
                            f" ({self._init_retry_count}/8): {e}"
                        )
                        if on_error is not None:
                            on_error(msg)
                        self._sleep_with_stop_check(float(wait_seconds))
                        continue
                if on_error is not None:
                    on_error(f"游戏初始化错误: {str(e)}")
                self._sleep_with_stop_check(2.0)
                return

            try:
                if self._back_init_menu_with_tool_policy(on_error) is False:
                    log.warning("自动换饼返回主界面失败，准备重新初始化后重试")
                    self._sleep_with_stop_check(1.0)
                    continue
                make_enkephalin_module(cancel=False, skip=False, on_stall=on_error)
                while not auto.find_element("enkephalin/lunacy_assets.png", take_screenshot=True):
                    auto.click_element("enkephalin/use_lunacy_assets.png")
                current_enkephalin = get_current_enkephalin()
                if current_enkephalin is None:
                    log.warning("无法识别当前体力，跳过本次循环")
                    self._sleep_with_stop_check(30.0)
                    continue
                timing = None
                for _ in range(60):
                    timing = get_the_timing(return_time=True)
                    if timing:
                        break
                if timing is None:
                    log.warning("无法获取体力回复时间，跳过本次循环")
                    self._sleep_with_stop_check(60.0)
                    continue
                auto.mouse_click_blank()
                if current_enkephalin >= 20:
                    make_enkephalin_module(skip=False, on_stall=on_error)
                sleep_time = (20 - current_enkephalin % 20 - 1) * 6 * 60 + timing
                if on_waiting is not None:
                    on_waiting(current_enkephalin, timing, sleep_time)
                if self.kill_game_enabled:
                    kill_game()
                self._sleep_with_stop_check(float(sleep_time))
            except (userStopError, EnkephalinStallError):
                return

    def _back_init_menu_with_tool_policy(self, on_error: Callable[[str], None] | None = None) -> bool:
        restart_timeout = 180.0 if cfg.simulator else 120.0
        restart_cooldown = 120.0 if cfg.simulator else 60.0
        start_time = monotonic()

        while self.production_running:
            if back_init_menu(allow_restart=False):
                return True

            elapsed = monotonic() - start_time
            if elapsed < restart_timeout:
                log.warning(f"自动换饼返回主界面未完成，已尝试{int(elapsed)}秒，继续尝试")
                self._sleep_with_stop_check(1.5)
                continue

            now = monotonic()
            since_last_restart = now - self._last_back_init_restart_time
            if since_last_restart < restart_cooldown:
                wait_seconds = max(1, int(restart_cooldown - since_last_restart))
                log.warning(f"自动换饼返回主界面超时，但仍在重启冷却期，等待{wait_seconds}秒后继续尝试")
                self._sleep_with_stop_check(float(min(wait_seconds, 5)))
                continue

            log.error(f"自动换饼返回主界面超时（{int(elapsed)}秒），执行一次重启恢复")
            self._last_back_init_restart_time = now
            try:
                kill_game()
                from tasks.base.script_task_scheme import init_game

                init_game()
                self._set_win(on_error)
            except userStopError:
                raise
            except Exception as e:
                log.error(f"自动换饼重启后初始化失败: {e}")
                if on_error is not None:
                    on_error(f"自动换饼重启后初始化失败: {e}")
                self._sleep_with_stop_check(2.0)
            start_time = monotonic()

        return False

    def _sleep_with_stop_check(self, seconds: float) -> None:
        end_time = monotonic() + max(0.0, seconds)
        while monotonic() < end_time and self.production_running:
            remain = end_time - monotonic()
            self.stop_event.wait(max(0.05, min(0.5, remain)))

    @staticmethod
    def _is_set_window_access_denied(error: Exception) -> bool:
        args = getattr(error, "args", ())
        if len(args) >= 2:
            try:
                if int(args[0]) == 5 and str(args[1]) == "SetWindowPos":
                    return True
            except Exception:
                pass
        msg = str(error)
        return "SetWindowPos" in msg and ("拒绝访问" in msg or "Access is denied" in msg)

    def _set_win(self, on_error: Callable[[str], None] | None = None) -> None:
        if cfg.simulator:
            return
        try:
            hwnd = screen.handle.hwnd
            if hwnd == 0 or not win32gui.IsWindow(hwnd):
                log.debug("自动换饼跳过窗口置顶恢复：未获取到有效游戏窗口句柄")
                return
            win32gui.SetWindowPos(
                hwnd,
                win32con.HWND_NOTOPMOST,
                0,
                0,
                0,
                0,
                win32con.SWP_NOMOVE | win32con.SWP_NOSIZE,
            )
        except Exception as e:
            if on_error is not None:
                on_error(f"窗口设置错误: {str(e)}")
