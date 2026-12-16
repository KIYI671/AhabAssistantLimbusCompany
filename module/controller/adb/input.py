from collections.abc import Callable
from dataclasses import dataclass
from typing import Protocol

from adbutils import AdbDevice

from module.controller.adb.pyminitouch import MNTDevice
from module.controller.adb.touch_geometry import TouchGeometry, select_display_touchscreen
from module.controller.input import Key, Point, Stroke
from module.logger import log

# Android KeyEvent 键码表，需与 Key 枚举保持同步。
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
    """
    封装单次 ADB 输入所需的设备连接与自然方向分辨率。

    `natural_size` 来自 `wm size`，即画面在自然方向下的宽高。
    """

    device: AdbDevice
    touch: MNTDevice
    natural_size: tuple[int, int]

    def touch_geometry(self) -> TouchGeometry:
        """
        读取当前主屏触控设备并构造截图像素到 minitouch 触控坐标的换算参数。

        转屏或重连后触控设备和方向可能变化，因此每次发送前都重新读取；若 minitouch 绑定的设备已不是主屏触控设备则抛出 RuntimeError。
        """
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
    def run_input(self, action: str, send: Callable[[AdbConnection], None]) -> None:
        """
        使用当前 ADB 连接调用 `send`，并在连接失效时重连后重试一次。

        重试时会传入新连接再次调用 `send`，因此 `send` 每次都要使用参数传入的连接，不能保存旧连接。
        """


class AdbInput:
    """
    通过 ADB shell 和 minitouch 实现 `Device` 接口。

    无移动单击直接发送 `input tap`（接收截图坐标）；其他轨迹交由 minitouch 执行，并先通过 `TouchGeometry` 换算为触控设备坐标。
    """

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
            connection.touch.perform(stroke, connection.touch_geometry())

        self.transport.run_input("滑动", attempt)

    def swipe(self, start: Point, end: Point, duration: float) -> None:
        """
        用 Android 的 `input swipe` 从 `start` 滑到 `end` 后抬起，`duration` 单位为秒。

        `input` 命令和 `input tap` 一样直接接收截图像素，不经过 minitouch 和 `TouchGeometry` 的触控坐标换算，只把终点限制在屏幕内。
        系统按时长匀速插值，表达不了 `Stroke` 的分段、停顿和按住，所以只用来代替整段的列表滚动。
        """

        def attempt(connection: AdbConnection) -> None:
            x, y = connection.touch_geometry().clamp(*end)
            milliseconds = max(1, round(duration * 1000))
            connection.device.shell(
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

        self.transport.run_input("滑动", attempt)

    def press(self, key: Key) -> None:
        try:
            self._shell("按键", f"input keyevent {key_list[key]}")
        except Exception as e:
            log.error(f"输入失败：{e}")
            raise

    def type_text(self, text: str) -> None:
        if not text:
            log.warning("未提供要输入的文本")
            return
        # `input text` 用 %s 表示空格。
        try:
            self._shell("输入文本", ["input", "text", text.replace(" ", "%s")])
        except Exception as e:
            log.error(f"输入文本失败：{e}")
            raise
