"""
ADB 设备上的输入：点击、按键和文字走 `adb shell input`，拖动和滚动走 minitouch。
"""

import random
from time import sleep

from module.config import cfg
from module.logger import log

from ..gesture import build_scroll_swipe_plan
from ..input import AbstractInput
from .device import AdbDevice, AdbSession

# Android KeyEvent 键码
ANDROID_KEY_CODES = {
    **{chr(ord("a") + i): 29 + i for i in range(26)},
    **{str(i): 7 + i for i in range(10)},
    "enter": 66,
    "esc": 111,
    "up": 19,
    "down": 20,
    "left": 21,
    "right": 22,
    "space": 62,
    "tab": 61,
    "shift": 59,
    "ctrl": 113,
    "alt": 57,
}


def _touch_point(session: AdbSession, x: int, y: int) -> tuple[int, int]:
    """
    竖屏设备的触控坐标系相对画面转了 90°，把画面坐标换算成触控坐标。
    """
    return max(1, session.width - y), x


class AdbInput(AbstractInput):
    def __init__(self, device: AdbDevice) -> None:
        super().__init__()
        self._device = device

    def mouse_click(self, x, y, times=1, move_back=False) -> bool:
        log.debug(f"点击位置:({x},{y})")

        def _tap(session: AdbSession) -> None:
            # 多次点击执行很快所以暂停放到循环外
            for _ in range(times):
                session.adb.shell(f"input tap {x} {y}")

        self._device.call("点击", _tap)
        self.wait_pause()
        return True

    def mouse_click_blank(self, coordinate=(1, 1), times=1, move_back=False) -> bool:
        log.debug("点击（1，1）空白位置")
        x = coordinate[0] + random.randint(0, 10)
        y = coordinate[1] + random.randint(0, 10)
        for _ in range(times):
            self.mouse_click(x, y)
        self.wait_pause()
        return True

    def mouse_drag_down(self, x, y, reverse=1, move_back=True) -> None:
        scale = cfg.set_win_size / 1080
        self.mouse_drag(x, y, 0.4, 0, int(300 * scale * reverse))

    def mouse_scroll(self, direction: int = -3) -> bool:
        """占位"""
        return True

    def mouse_to_blank(self, coordinate=(1, 1), move_back=False) -> None:
        """占位"""
        return

    def key_press(self, key: str) -> None:
        self._device.open()
        try:
            cmd = f"input keyevent {ANDROID_KEY_CODES[key]}"
            self._device.call("按键", lambda s: s.adb.shell(cmd))
        except Exception as e:
            log.error(f"输入失败：{e}")

    def input_text(self, text: str) -> None:
        if not text:
            log.warning("未提供要输入的文本")
            return
        self._device.open()
        # Android 的 input text 需要把空格写成 %s
        send_text = text.replace(" ", "%s")
        try:
            self._device.call("输入文本", lambda s: s.adb.shell(["input", "text", send_text]))
        except Exception as e:
            log.error(f"输入文本失败：{e}")

    def mouse_drag(self, x, y, drag_time=0.2, dx=0, dy=0, move_back=True) -> None:
        def _drag(session: AdbSession) -> None:
            if session.native_landscape:
                end_x = x + dx if x + dx <= session.width else session.width - 1
                end_y = y + dy if y + dy <= session.height else session.height - 1
                start, end = (x, y), (end_x, end_y)
            else:
                start, end = _touch_point(session, x, y), _touch_point(session, x + dx, y + dy)
            session.touch.ext_smooth_swipe([start, end], duration=drag_time * 1000 / 10, part=50, no_up=True)
            sleep(max(0.5, drag_time * 0.3))
            session.touch.up()

        self._device.call("滑动", _drag)

    def mouse_swipe_for_scroll(self, x, y, duration=0.3, dx=0, dy=0, move_back=True) -> None:
        session = self._device.open()
        if session.native_landscape:
            end_x = max(1, min(x + dx, session.width - 1))
            end_y = max(1, min(y + dy, session.height - 1))
            duration_ms = max(1, round(duration * 1000))
            command = ["input", "swipe", *(str(round(v)) for v in (x, y, end_x, end_y)), str(duration_ms)]
            self._device.call("蓝叠原生快速滑动", lambda s: s.adb.shell(command))
            return

        plan = build_scroll_swipe_plan(x, y, dx, dy, duration)
        self._device.call(
            "快速滑动并立即抬起",
            lambda s: s.touch._send_swipe_plan_in_one_batch(
                [(_touch_point(s, *point), move_duration) for point, move_duration in plan]
            ),
        )

    def mouse_drag_link(self, position: list[tuple[int, int]], drag_time=0.15, move_back=False) -> None:
        log.debug(f"开始拉链，列表{position}")
        self._device.call(
            "链式滑动",
            lambda s: s.touch.swipe([(s.width - y, x) for x, y in position], duration=drag_time * 1000),
        )
