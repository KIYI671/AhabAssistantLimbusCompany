from abc import abstractmethod
from contextlib import AbstractContextManager
from dataclasses import dataclass
from enum import StrEnum
from typing import Protocol, runtime_checkable

# 游戏截图像素坐标，Windows 下等于客户区坐标。ADB input tap 和 MuMu IPC 直接使用它，仅 minitouch 需要通过 TouchGeometry 换算。
type Point = tuple[float, float]


class Key(StrEnum):
    """
    定义跨后端通用的逻辑按键名。

    保留全部按键，不要按当前是否用到而删减。新增按键时，ADB、MuMu 和 Win32 后台/移窗的三张按键码表都要同步加上，否则按到该键会抛出 KeyError；枚举值也必须是 pyautogui 认识的键名，Win32 前台直接把它交给 pyautogui。
    """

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
    """
    描述触摸轨迹中的单段移动，坐标为截图像素，时间单位为秒。

    `pause` 是到达终点 `to` 后的停留时长。`steps` 为 None 时按 10 ms 一步切分；为 1 时到时间后一步跳到 `to`，MuMu 翻页用它重复发送静止触点。
    """

    to: Point
    duration: float = 0
    pause: float = 0
    steps: int | None = None


@dataclass(frozen=True, slots=True)
class Stroke:
    """
    描述一次完整的按下、移动与抬起轨迹，坐标为截图像素，时间单位为秒。

    `hold` 是按下后、第一段移动之前的等待；每段 `Segment.pause` 是到达该段终点后的停留；`after_release` 是抬起后的等待，MuMu 单击把它当作连点间隔。
    """

    start: Point
    segments: tuple[Segment, ...] = ()
    hold: float = 0
    after_release: float = 0

    @property
    def instant_tap(self) -> bool:
        """
        判断当前轨迹是否为无移动且无额外等待的单击。

        为真时，ADB 改发 `input tap`，Win32 前台改用 `pyautogui.click`，不走逐段触控播放。
        """
        return not self.segments and not self.hold and not self.after_release


class Device(Protocol):
    """
    定义输入设备后端要实现的接口。

    手势、连点和暂停都由 `Interactions` 和 `Gestures` 决定，新后端（如 macOS、AVD gRPC）只实现这三个方法，不需要知道游戏怎么玩。`perform`、`press`、`type_text` 失败时都要抛出异常，不要只记日志。
    """

    def perform(self, stroke: Stroke) -> None:
        """
        执行 `stroke`，等它在设备上执行完再返回。

        任务紧接着会截图判断结果，不能提前返回。中途出错也要抬起触点，否则游戏会一直处于按住状态。
        """

    def press(self, key: Key) -> None: ...

    def type_text(self, text: str) -> None: ...


@runtime_checkable
class Wheel(Protocol):
    """
    定义可选的鼠标滚轮接口。

    触控设备发不出滚轮事件，因此由支持滚轮的后端单独实现。
    """

    @abstractmethod
    def wheel(self, direction: int) -> None:
        """
        按 `direction` 的正负滚动滚轮：正值向上滚，负值向下滚。
        """


@runtime_checkable
class Cursor(Protocol):
    """
    定义可选的光标与窗口位置控制接口。

    仅桌面端后端实现，用于把光标移离识别画面，以及在一组输入结束后复位光标或窗口。
    """

    @abstractmethod
    def move_cursor(self, point: Point, move_back: bool) -> bool:
        """
        将光标移到屏幕坐标 `point`，避免光标挡住要识别的画面。

        `point` 是屏幕坐标，不是截图坐标。返回 False 表示本次没有移动光标，例如光标不在游戏窗口内或窗口未激活时。
        """

    @abstractmethod
    def preserve_position(self, move_back: bool, *, activate_first: bool) -> AbstractContextManager[bool]:
        """
        在一组输入结束后按需复位光标或窗口位置。

        上下文产出的布尔值表示结束时是否复位光标。`activate_first` 只在下拉时为真：后台和移窗输入要先激活窗口再定位，其他操作先定位再激活。
        """
