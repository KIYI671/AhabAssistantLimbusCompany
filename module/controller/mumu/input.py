from time import sleep
from typing import Protocol

from module.controller.input import Key, Point
from module.controller.playback import RealtimeTouch

# MuMu nemu IPC 使用的 Linux input 键码表，需与 Key 枚举保持同步。
usual_key_code = {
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


class MumuIPC(Protocol):
    """
    定义 MuMu nemu IPC 的触控与按键发送接口。

    触控坐标直接接收截图像素，不像 minitouch 那样需要通过 `TouchGeometry` 换算。
    """

    def down(self, x: float, y: float) -> None: ...

    def up(self) -> None: ...

    def key_event(self, code: int, *, pressed: bool) -> None: ...

    def input_text(self, text: str) -> None: ...


class MumuInput(RealtimeTouch):
    """
    通过 MuMu nemu IPC 实现 `Device` 接口，直接使用截图像素坐标。
    """

    def __init__(self, device: MumuIPC) -> None:
        self.device = device

    def press(self, key: Key) -> None:
        code = usual_key_code[key]
        self.device.key_event(code, pressed=True)
        sleep(0.015)
        self.device.key_event(code, pressed=False)

    def type_text(self, text: str) -> None:
        self.device.input_text(text)

    def down(self, point: Point) -> None:
        self.device.down(*point)

    # MuMu 在抬起前连续发送 down 来移动同一触点。
    move = down

    def up(self, point: Point) -> None:
        self.device.up()
