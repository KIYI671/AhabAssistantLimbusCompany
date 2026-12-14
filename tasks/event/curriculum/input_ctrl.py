"""切磋啄春特训：底层截图与点击封装（复用 AALC 节流，绝不移动用户鼠标）。"""

from __future__ import annotations

import sys
from math import hypot
from time import sleep

from . import config as C

# 后台增强模式（window_move）防悬停窗口抖动参数
JITTER_PIN_RADIUS = 60
JITTER_SHIFT = 80
JITTER_MIN_SHIFT = 24
JITTER_AWAY_SECONDS = 0.07
JITTER_RETURN_SECONDS = 0.05


def log_msg(message: str, level: str = "info") -> None:
    """优先写入 AALC 日志，不可用时输出到 stderr。"""
    try:
        from module.logger import log

        getattr(log, level, log.info)(message)
    except Exception:
        sys.stderr.write(f"[{level.upper()}] {message}\n")


def _axis_shift(prefer: int, win_origin: int, win_extent: int, work_lo: int, work_hi: int) -> int:
    """计算单轴抖动位移（朝屏幕工作区内侧挪动，空间不足返回 0）。"""
    room_pos = work_hi - (win_origin + win_extent)
    room_neg = win_origin - work_lo
    sign = prefer if room_pos == room_neg else (1 if room_pos > room_neg else -1)
    room = room_pos if sign > 0 else room_neg
    if room < JITTER_MIN_SHIFT:
        sign = -sign
        room = room_pos if sign > 0 else room_neg
        if room < JITTER_MIN_SHIFT:
            return 0
    return sign * min(JITTER_SHIFT, int(room))


def _set_window_pos_now(hwnd: int, x: int, y: int, *, redraw: bool) -> None:
    import win32con
    import win32gui

    flags = (
        win32con.SWP_NOSIZE
        | win32con.SWP_NOZORDER
        | win32con.SWP_NOACTIVATE
        | win32con.SWP_NOSENDCHANGING
    )
    if not redraw:
        flags |= win32con.SWP_NOREDRAW
    win32gui.SetWindowPos(hwnd, None, int(x), int(y), 0, 0, flags)


class InputController:
    """封装 AALC 的截图与点击接口，保持分辨率缩放与节流一致。"""

    def __init__(self, auto=None, on_action=None):
        self._auto = auto
        self.on_action = on_action
        self.frame_size: tuple[int, int] = (C.BASE_WIDTH, C.BASE_HEIGHT)
        self._diag_logged = False

    @property
    def auto(self):
        if self._auto is None:
            from module.automation import auto as _auto

            self._auto = _auto
        return self._auto

    def emit(self, text: str) -> None:
        log_msg(text)
        if self.on_action is not None:
            try:
                self.on_action(text)
            except Exception:
                pass

    def capture(self, interval: float | None = None):
        """截取一帧并返回 ScreenView（灰度立即可用，彩色按需裁 ROI）。"""
        from .vision import ScreenView

        shot = self.auto.take_screenshot(gray=False, interval=interval)
        if shot is None:
            return None
        import numpy as np

        gray = np.array(shot.convert("L"))
        size = (int(shot.size[0]), int(shot.size[1]))
        self.frame_size = size
        if not self._diag_logged:
            self._diag_logged = True
            try:
                from module.config import cfg
                from module.game_and_screen import screen as scr

                cw, ch = scr.handle.width(True), scr.handle.height(True)
                log_msg(
                    f"[诊断] 截图={size} 客户区={(cw, ch)} set_win_size={getattr(cfg, 'set_win_size', '?')}",
                    level="debug",
                )
            except Exception:
                pass
        return ScreenView(gray=gray, size=size, pil_image=shot)

    @staticmethod
    def _is_window_move_mode() -> bool:
        try:
            from module.config import cfg

            return getattr(cfg, "win_input_type", None) == "window_move"
        except Exception:
            return False

    def _jitter_hover(self, x: int, y: int) -> bool:
        """光标正好停在目标上时轻移游戏窗口再归位，只读光标位置，绝不移动用户鼠标。"""
        try:
            import win32api

            from module.game_and_screen import screen as scr

            hwnd = scr.handle.hwnd
            if not hwnd:
                return False
            client = scr.handle.rect(True)
            win = scr.handle.rect()
            if client[2] <= client[0] or client[3] <= client[1]:
                return False
            if win[2] <= win[0] or win[3] <= win[1]:
                return False

            pointer = win32api.GetCursorPos()
            target_x, target_y = client[0] + int(x), client[1] + int(y)
            if hypot(pointer[0] - target_x, pointer[1] - target_y) > JITTER_PIN_RADIUS:
                return False

            work = scr.handle.monitor_info["Work"]
            dx = _axis_shift(
                -1 if int(x) > (client[2] - client[0]) / 2 else 1,
                win[0],
                win[2] - win[0],
                work[0],
                work[2],
            )
            dy = _axis_shift(
                -1 if int(y) > (client[3] - client[1]) / 2 else 1,
                win[1],
                win[3] - win[1],
                work[1],
                work[3],
            )
            if dx == 0 and dy == 0:
                return False

            base = (win[0], win[1])
            at_base = True
            try:
                _set_window_pos_now(hwnd, base[0] + dx, base[1] + dy, redraw=True)
                at_base = False
                sleep(JITTER_AWAY_SECONDS)
                _set_window_pos_now(hwnd, base[0], base[1], redraw=True)
                at_base = True
                sleep(JITTER_RETURN_SECONDS)
            finally:
                if not at_base:
                    try:
                        _set_window_pos_now(hwnd, base[0], base[1], redraw=False)
                    except Exception:
                        pass
            return True
        except Exception as exc:
            log_msg(f"窗口抖动失败，按原路径点击：{exc!r}", level="debug")
            return False

    def click(
        self,
        point_base: tuple[int, int],
        label: str,
        *,
        offset: bool = True,
    ) -> None:
        """按 1920x1080 基准坐标点击，走 AALC 统一节流通道。"""
        self.emit(f"{label} @ {point_base[0]},{point_base[1]}")
        if getattr(self.auto, "screenshot", None) is None:
            self.auto.take_screenshot(gray=False)
        shot = getattr(self.auto, "screenshot", None)
        if shot is not None:
            self.frame_size = (int(shot.size[0]), int(shot.size[1]))
        x, y = C.scale_point(point_base, self.frame_size)
        if self._is_window_move_mode():
            self._jitter_hover(x, y)
        self.auto.mouse_action_with_pos((x, y), offset=offset, action="click", times=1)
