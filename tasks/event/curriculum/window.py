"""切磋啄春特训：按 AALC 设置对齐与恢复游戏窗口。"""

from __future__ import annotations

import time

from .input_ctrl import log_msg


class WindowAligner:
    """运行前按 AALC 设置对齐游戏窗口（带 10 秒超时），结束后按设置恢复样式。"""

    def __init__(self, should_stop=None):
        self._should_stop = should_stop
        self._did_set_win = False

    def _stopped(self) -> bool:
        return bool(self._should_stop and self._should_stop())

    def apply(self) -> None:
        from module.automation import auto
        from module.config import cfg

        self._did_set_win = False
        if self._stopped():
            return

        try:
            auto.init_input()
        except Exception as exc:
            log_msg(f"输入模块初始化失败：{exc}", level="debug")

        if cfg.simulator or not getattr(cfg, "set_windows", False):
            return

        from module.game_and_screen import screen

        # 只附着已有窗口，不调 screen.init_handle() 避免误触发 Steam 启动报错
        if not screen.handle.hwnd:
            screen.handle.init_handle(screen.title)
        if not screen.handle.hwnd:
            log_msg("窗口设置失败：未找到游戏窗口句柄", level="warning")
            return

        target_w = int(cfg.set_win_size * 16 / 9)
        target_h = int(cfg.set_win_size)
        target = (target_w, target_h)
        target_str = f"{target_w}×{target_h}"

        self._prepare_window(screen, target)

        framed = False
        if self._client_size(screen) == target:
            offset = self._client_offset(screen)
            if offset == (0, 0):
                log_msg(f"游戏窗口已是 {target_str}，跳过调整")
                return
            framed = True

        if self._stopped():
            return
        self._did_set_win = True

        if framed:
            self._safe_call(lambda: screen.reduce_miscontact(cfg.set_win_position))
            if self._client_size(screen) == target:
                log_msg(f"游戏窗口已按 AALC 设置调整为 {target_str}")
                return

        self._safe_call(lambda: screen.adjust_win_size(target))
        self._safe_call(lambda: screen.reduce_miscontact(cfg.set_win_position))
        self._safe_call(lambda: screen.adjust_win_size(target))
        self._safe_call(lambda: screen.adjust_win_position(cfg.set_win_position))

        deadline = time.time() + 10.0
        while True:
            if self._client_size(screen) == target:
                log_msg(f"游戏窗口已按 AALC 设置调整为 {target_str}")
                return
            if self._stopped():
                return
            if time.time() >= deadline:
                cur = self._client_size(screen)
                cur_str = f"{cur[0]}×{cur[1]}" if cur else "未知"
                log_msg(f"窗口分辨率未达 {target_str}（当前 {cur_str}），继续运行", level="warning")
                return
            time.sleep(0.5)
            self._safe_call(lambda: screen.adjust_win_size(target))
            self._safe_call(lambda: screen.adjust_win_position(cfg.set_win_position))

    def restore(self) -> None:
        if not self._did_set_win:
            return
        try:
            from module.config import cfg

            if not (cfg.set_reduce_miscontact and not cfg.simulator):
                return
            from module.game_and_screen import screen

            screen.reset_win(activate=False)
        except Exception:
            pass

    @staticmethod
    def _safe_call(fn) -> None:
        try:
            fn()
        except Exception as exc:
            log_msg(f"窗口调整步骤异常：{exc}", level="debug")

    @staticmethod
    def _client_size(screen) -> tuple[int, int] | None:
        try:
            w, h = int(screen.handle.width(True)), int(screen.handle.height(True))
            return (w, h) if w > 0 and h > 0 else None
        except Exception:
            return None

    @staticmethod
    def _client_offset(screen) -> tuple[int, int] | None:
        try:
            dx, dy = screen.handle.client_to_window(0, 0)
            return int(dx), int(dy)
        except Exception:
            return None

    def _prepare_window(self, screen, target: tuple[int, int]) -> None:
        try:
            if screen.handle.isMinimized:
                screen.handle.restore()
                time.sleep(0.3)
        except Exception:
            pass

        if self._is_fullscreen(screen, target):
            try:
                if not screen.handle.isActive:
                    screen.handle.setForeground()
                    time.sleep(0.2)
                screen.handle.switchFullScreenMode()
                time.sleep(0.5)
            except Exception as exc:
                log_msg(f"退出全屏失败：{exc}", level="debug")

        if self._is_maximized(screen):
            try:
                screen.handle.setMaximized(False)
                time.sleep(0.3)
            except Exception as exc:
                log_msg(f"取消最大化失败：{exc}", level="debug")

    @staticmethod
    def _is_maximized(screen) -> bool:
        try:
            import win32con
            import win32gui

            hwnd = screen.handle.hwnd
            return bool(hwnd and win32gui.GetWindowPlacement(hwnd)[1] == win32con.SW_SHOWMAXIMIZED)
        except Exception:
            return False

    @classmethod
    def _is_fullscreen(cls, screen, target: tuple[int, int]) -> bool:
        client = cls._client_size(screen)
        if not client or client == target:
            return False
        try:
            sw, sh = screen.handle.monitor_size()
            return bool(sw and sh and client[0] >= sw - 2 and client[1] >= sh - 2)
        except Exception:
            return False
