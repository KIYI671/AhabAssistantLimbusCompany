"""
MuMu 输入：点击、拖动、滑动、按键和文字都走 nemu IPC 的原生触控注入。
"""

import time

from module.config import cfg
from module.logger import log

from ..gesture import build_scroll_swipe_plan, insert_swipe
from ..input import AbstractInput
from .nemu_ipc import NemuIpc

MUMU_KEY_CODES = {
    "q": 16,
    "w": 17,
    "e": 18,
    "r": 19,
    "t": 20,
    "y": 21,
    "u": 22,
    "i": 23,
    "o": 24,
    "p": 25,
    "a": 30,
    "s": 31,
    "d": 32,
    "f": 33,
    "g": 34,
    "h": 35,
    "j": 36,
    "k": 37,
    "l": 38,
    "z": 44,
    "x": 45,
    "c": 46,
    "v": 47,
    "b": 48,
    "n": 49,
    "m": 50,
    "1": 2,
    "2": 3,
    "3": 4,
    "4": 5,
    "5": 6,
    "6": 7,
    "7": 8,
    "8": 9,
    "9": 10,
    "0": 11,
    "enter": 28,
    "esc": 1,
    "up": 103,
    "down": 108,
    "left": 105,
    "right": 106,
    "space": 57,
    "tab": 15,
    "shift": 42,
    "ctrl": 29,
    "alt": 56,
}

MUMU_TEAM_SCROLL_ESCAPE_DISTANCE_AT_1080P = 60
MUMU_TEAM_SCROLL_ESCAPE_HOLD_DURATION = 0.1
MUMU_TEAM_SCROLL_SETTLE_DURATION = 0.5
MUMU_TEAM_SCROLL_SETTLE_STEP_DURATION = 0.05


class MumuInput(AbstractInput):
    def __init__(self, ipc: NemuIpc) -> None:
        super().__init__()
        self._ipc = ipc

    def _click(self, x, y) -> None:
        log.debug(f"点击位置:({x},{y})", stacklevel=2)
        self._ipc.down(x, y)
        time.sleep(0.015)
        self._ipc.up()
        time.sleep(0.035)

    def _swipe(self, x1, y1, x2, y2, duration, min_distance=10) -> None:
        for point in insert_swipe(p0=(x1, y1), p3=(x2, y2), min_distance=min_distance):
            self._ipc.down(*point)
            time.sleep(duration / min_distance)

        time.sleep(0.2)
        self._ipc.up()
        time.sleep(0.050)

    def key_press(self, key: str) -> None:
        self._ipc.key_down(MUMU_KEY_CODES[key])
        time.sleep(0.015)
        self._ipc.key_up(MUMU_KEY_CODES[key])

    def input_text(self, text: str) -> None:
        if not text:
            log.warning("未提供要粘贴的文本")
            return
        try:
            ret = self._ipc.input_text(text)
        except Exception as e:
            log.error(f"粘贴操作发生异常: {e}")
            return
        if ret == 0:
            log.debug(f"成功粘贴文本: {text}")
        else:
            log.warning(f"粘贴文本失败，返回值: {ret}")

    def mouse_click(self, x, y, times=1, move_back=False) -> bool:
        for _ in range(times):
            self._click(x, y)

        self.wait_pause()
        return True

    def mouse_drag_down(self, x, y, reverse=1, move_back=True) -> None:
        scale = cfg.set_win_size / 1080
        self._swipe(x1=x, y1=y, x2=x, y2=y + int(300 * scale * reverse), duration=0.4)

    def mouse_drag(self, x, y, drag_time=0.1, dx=0, dy=0, move_back=True) -> None:
        self._ipc.down(x, y)
        for point in insert_swipe(p0=(x, y), p3=(x + dx, y + dy)):
            self._ipc.down(*point)
            time.sleep(0.020)

        time.sleep(max(drag_time * 0.3, 0.5))
        self._ipc.up()

    def mouse_swipe_for_scroll(self, x, y, duration=0.3, dx=0, dy=0, move_back=True) -> None:
        points = insert_swipe(p0=(x, y), p3=(x + dx, y + dy), speed=8, min_distance=1)
        self._ipc.down(x, y)
        try:
            for point in points:
                self._ipc.down(*point)
                time.sleep(0.020)

            time.sleep(0.200)
        finally:
            self._ipc.up()

    def mouse_swipe_for_team_scroll(self, x, y, duration=0.3, dx=0, dy=0, move_back=True) -> None:
        """Scroll the team list without triggering team reordering or momentum."""
        distance = (dx**2 + dy**2) ** 0.5
        if distance == 0:
            return

        escape_distance = MUMU_TEAM_SCROLL_ESCAPE_DISTANCE_AT_1080P * cfg.set_win_size / 1080
        unit_x = dx / distance
        unit_y = dy / distance
        # Upward page swipes must begin inside the visible team rows. Downward
        # reset swipes shift their touch point instead, keeping the endpoint
        # inside the client while preserving the same post-escape distance.
        shift_start = dy > 0
        touch_x = x - unit_x * escape_distance if shift_start else x
        touch_y = y - unit_y * escape_distance if shift_start else y
        plan = build_scroll_swipe_plan(
            touch_x,
            touch_y,
            dx + unit_x * escape_distance,
            dy + unit_y * escape_distance,
            duration,
            escape_distance=escape_distance,
            escape_duration=0,
        )
        self._ipc.down(*plan[0][0])
        try:
            if len(plan) > 1:
                escape, escape_duration = plan[1]
                time.sleep(escape_duration)
                self._ipc.down(*escape)
                # Give the game one render frame to recognize this as a scroll
                # before measuring the remaining, row-accurate part of the drag.
                time.sleep(MUMU_TEAM_SCROLL_ESCAPE_HOLD_DURATION)

                end, remaining_duration = plan[-1]
                if end != escape:
                    move_x = end[0] - escape[0]
                    move_y = end[1] - escape[1]
                    point_spacing = 8 * cfg.set_win_size / 1080
                    segment_count = max(int((move_x**2 + move_y**2) ** 0.5 / point_spacing), 1)
                    segment_duration = remaining_duration / segment_count
                    for step in range(1, segment_count + 1):
                        time.sleep(segment_duration)
                        ratio = step / segment_count
                        self._ipc.down(escape[0] + move_x * ratio, escape[1] + move_y * ratio)

                settle_steps = round(MUMU_TEAM_SCROLL_SETTLE_DURATION / MUMU_TEAM_SCROLL_SETTLE_STEP_DURATION)
                # Refresh the stationary contact while holding it. MuMu's
                # velocity tracker then sees an explicit zero-speed tail.
                for _ in range(settle_steps):
                    time.sleep(MUMU_TEAM_SCROLL_SETTLE_STEP_DURATION)
                    self._ipc.down(*end)
        finally:
            self._ipc.up()

    def mouse_scroll(self, direction: int = -3) -> bool:
        return True

    def mouse_click_blank(self, coordinate=(1, 1), times=1, move_back=False) -> bool:
        self.mouse_click(coordinate[0], coordinate[1], times, move_back)
        return True

    def mouse_to_blank(self, coordinate=(1, 1), move_back=False) -> None:
        return

    def mouse_drag_link(self, position: list[tuple[int, int]], drag_time=0.25, move_back=False) -> None:
        min_distance = 10
        self._ipc.down(position[0][0], position[0][1])
        previous = (position[0][0], position[0][1])
        for pos in position[1:]:
            for point in insert_swipe(p0=previous, p3=(pos[0], pos[1]), min_distance=min_distance):
                self._ipc.down(*point)
                time.sleep(drag_time / min_distance)
            previous = (pos[0], pos[1])

        time.sleep(0.5)
        self._ipc.up()
        time.sleep(0.050)
