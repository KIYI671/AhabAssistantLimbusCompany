from abc import abstractmethod
from contextlib import AbstractContextManager
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol, runtime_checkable

type Point = tuple[float, float]


class Key(StrEnum):
    LETTER_A = "a"
    LETTER_B = "b"
    LETTER_C = "c"
    LETTER_D = "d"
    LETTER_E = "e"
    LETTER_F = "f"
    LETTER_G = "g"
    LETTER_H = "h"
    LETTER_I = "i"
    LETTER_J = "j"
    LETTER_K = "k"
    LETTER_L = "l"
    LETTER_M = "m"
    LETTER_N = "n"
    LETTER_O = "o"
    LETTER_P = "p"
    LETTER_Q = "q"
    LETTER_R = "r"
    LETTER_S = "s"
    LETTER_T = "t"
    LETTER_U = "u"
    LETTER_V = "v"
    LETTER_W = "w"
    LETTER_X = "x"
    LETTER_Y = "y"
    LETTER_Z = "z"
    DIGIT_0 = "0"
    DIGIT_1 = "1"
    DIGIT_2 = "2"
    DIGIT_3 = "3"
    DIGIT_4 = "4"
    DIGIT_5 = "5"
    DIGIT_6 = "6"
    DIGIT_7 = "7"
    DIGIT_8 = "8"
    DIGIT_9 = "9"
    ENTER = "enter"
    ESC = "esc"
    SPACE = "space"
    TAB = "tab"
    SHIFT = "shift"
    CTRL = "ctrl"
    ALT = "alt"
    UP = "up"
    DOWN = "down"
    LEFT = "left"
    RIGHT = "right"


@dataclass(frozen=True, slots=True)
class Segment:
    to: Point
    duration: float = 0
    pause: float = 0
    steps: int | None = None


@dataclass(frozen=True, slots=True)
class Stroke:
    """截图像素坐标，时间单位为秒。hold 从按下开始，pause 从到达该段终点开始。"""

    start: Point
    segments: tuple[Segment, ...] = ()
    hold: float = 0
    after_release: float = 0

    @property
    def instant_tap(self) -> bool:
        return not self.segments and not self.hold and not self.after_release


class Device(Protocol):
    def perform(self, stroke: Stroke) -> None: ...

    def press(self, key: Key) -> None: ...

    def type_text(self, text: str) -> None: ...


@runtime_checkable
class Wheel(Protocol):
    @abstractmethod
    def wheel(self, direction: int) -> None: ...


@runtime_checkable
class Cursor(Protocol):
    @abstractmethod
    def move_cursor(self, point: Point, move_back: bool) -> bool: ...

    @abstractmethod
    def preserve_position(self, move_back: bool, *, activate_first: bool) -> AbstractContextManager[bool]: ...
