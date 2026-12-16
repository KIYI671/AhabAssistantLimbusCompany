from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from adbutils import AdbDevice

from module.controller.adb.pyminitouch import MNTDevice
from module.controller.adb.touch_geometry import TouchGeometry, select_display_touchscreen
from module.controller.input import Key, Point, Stroke
from module.logger import log

key_list = {
    "a": 29,
    "b": 30,
    "c": 31,
    "d": 32,
    "e": 33,
    "f": 34,
    "g": 35,
    "h": 36,
    "i": 37,
    "j": 38,
    "k": 39,
    "l": 40,
    "m": 41,
    "n": 42,
    "o": 43,
    "p": 44,
    "q": 45,
    "r": 46,
    "s": 47,
    "t": 48,
    "u": 49,
    "v": 50,
    "w": 51,
    "x": 52,
    "y": 53,
    "z": 54,
    "0": 7,
    "1": 8,
    "2": 9,
    "3": 10,
    "4": 11,
    "5": 12,
    "6": 13,
    "7": 14,
    "8": 15,
    "9": 16,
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


@dataclass(frozen=True, slots=True)
class AdbConnection:
    device: AdbDevice
    touch: MNTDevice
    natural_size: tuple[int, int]
    is_bluestacks: bool

    def touch_geometry(self) -> TouchGeometry:
        screen = select_display_touchscreen(self.device.shell(["dumpsys", "input"]))
        selected = self.touch.server.touch_screen
        if screen.path != selected.path:
            raise RuntimeError(f"minitouch 使用的 {selected.path} 已不是主屏触控设备，当前为 {screen.path}")
        return TouchGeometry(
            *self.natural_size,
            screen.orientation,
            int(self.touch.connection.max_x),
            int(self.touch.connection.max_y),
        )


class AdbTransport(Protocol):
    def run_input(self, action: str, send: Callable[[AdbConnection], None]) -> None: ...


class ScrollStroke(Stroke):
    pass


class AdbInput:
    def __init__(self, transport: AdbTransport) -> None:
        self.transport = transport

    def _shell(self, description: str, command: str | list[str]) -> None:
        def send(connection: AdbConnection) -> None:
            connection.device.shell(command)

        self.transport.run_input(description, send)

    def perform(self, stroke: Stroke) -> None:
        if stroke.instant_tap:
            x, y = stroke.start
            self._shell("点击", f"input tap {x} {y}")
            return

        def attempt(connection: AdbConnection) -> None:
            geometry = connection.touch_geometry()
            if connection.is_bluestacks and isinstance(stroke, ScrollStroke):
                duration = sum(segment.duration for segment in stroke.segments)
                BlueStacksTouch(geometry, connection.device).swipe(stroke.start, stroke.segments[-1].to, duration)
            else:
                connection.touch.perform(stroke, geometry)

        self.transport.run_input("滑动", attempt)

    def press(self, key: Key) -> None:
        try:
            command = f"input keyevent {key_list[key]}"
            self._shell("按键", command)
        except Exception as e:
            log.error(f"输入失败：{e}")

    def type_text(self, text: str) -> None:
        if not text:
            log.warning("未提供要输入的文本")
            return
        command = ["input", "text", text.replace(" ", "%s")]
        try:
            self._shell("输入文本", command)
        except Exception as e:
            log.error(f"输入文本失败：{e}")


class BlueStacksTouch:
    # 蓝叠编队列表经 minitouch 滑动会误触发拖拽排序，滚动改用原生 input swipe (4a827f51)
    def __init__(self, geometry: TouchGeometry, connection: AdbDevice) -> None:
        self.geometry = geometry
        self.connection = connection

    def swipe(self, start: Point, end: Point, duration: float) -> None:
        x, y = self.geometry.clamp(*end)
        milliseconds = max(1, round(duration * 1000))
        self.connection.shell(
            [
                "input",
                "swipe",
                str(round(start[0])),
                str(round(start[1])),
                str(round(x)),
                str(round(y)),
                str(milliseconds),
            ]
        )
