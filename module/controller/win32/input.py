from abc import abstractmethod
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from time import sleep
from typing import TYPE_CHECKING, Protocol

import pyautogui
import pyperclip

from module.controller.input import Cursor, Key, Point, Stroke, Wheel
from module.controller.playback import RealtimeTouch
from module.logger import log
from utils.os_flags import IS_WINDOWS

if TYPE_CHECKING or IS_WINDOWS:
    import win32api
    import win32con
    import win32gui
    from pywintypes import error as PyWinTypesError

    key_list = {
        "a": 0x41,
        "b": 0x42,
        "c": 0x43,
        "d": 0x44,
        "e": 0x45,
        "f": 0x46,
        "g": 0x47,
        "h": 0x48,
        "i": 0x49,
        "j": 0x4A,
        "k": 0x4B,
        "l": 0x4C,
        "m": 0x4D,
        "n": 0x4E,
        "o": 0x4F,
        "p": 0x50,
        "q": 0x51,
        "r": 0x52,
        "s": 0x53,
        "t": 0x54,
        "u": 0x55,
        "v": 0x56,
        "w": 0x57,
        "x": 0x58,
        "y": 0x59,
        "z": 0x5A,
        "0": 0x30,
        "1": 0x31,
        "2": 0x32,
        "3": 0x33,
        "4": 0x34,
        "5": 0x35,
        "6": 0x36,
        "7": 0x37,
        "8": 0x38,
        "9": 0x39,
        "enter": win32con.VK_RETURN,
        "esc": win32con.VK_ESCAPE,
        "space": win32con.VK_SPACE,
        "tab": win32con.VK_TAB,
        "shift": win32con.VK_SHIFT,
        "ctrl": win32con.VK_CONTROL,
        "alt": win32con.VK_MENU,
        "up": win32con.VK_UP,
        "down": win32con.VK_DOWN,
        "left": win32con.VK_LEFT,
        "right": win32con.VK_RIGHT,
    }

    EXTENDED_KEY_VKS = frozenset(
        {
            win32con.VK_UP,
            win32con.VK_DOWN,
            win32con.VK_LEFT,
            win32con.VK_RIGHT,
            win32con.VK_HOME,
            win32con.VK_END,
            win32con.VK_PRIOR,
            win32con.VK_NEXT,
            win32con.VK_INSERT,
            win32con.VK_DELETE,
            win32con.VK_RCONTROL,
            win32con.VK_RMENU,
            win32con.VK_LWIN,
            win32con.VK_RWIN,
        }
    )

    MESSAGE_KEY_WPARAMS = {
        win32con.VK_LCONTROL: win32con.VK_CONTROL,
        win32con.VK_RCONTROL: win32con.VK_CONTROL,
        win32con.VK_LMENU: win32con.VK_MENU,
        win32con.VK_RMENU: win32con.VK_MENU,
    }


class Window(Protocol):
    @property
    def hwnd(self) -> int: ...

    @property
    def isMinimized(self) -> bool: ...

    @property
    def isActive(self) -> bool: ...

    def rect(self, client: bool = False) -> tuple[int, int, int, int]: ...

    def restore(self) -> None: ...

    def set_window_transparent(self) -> None: ...

    def set_window_pos(self, x: int, y: int) -> None: ...

    def client_to_window(self, x: int, y: int, /) -> tuple[int, int]: ...


@dataclass
class WindowsInput(RealtimeTouch, Cursor):
    window: Callable[[], Window]
    _activate_first = False

    @abstractmethod
    def _set_mouse_pos(self, x: int, y: int) -> None: ...

    @contextmanager
    def preserve_position(self, move_back: bool, *, activate_first: bool) -> Iterator[bool]:
        previous = self._activate_first
        self._activate_first = activate_first
        try:
            with self._position(move_back) as restored:
                yield restored
        finally:
            self._activate_first = previous

    @contextmanager
    def _position(self, move_back: bool) -> Iterator[bool]:
        original = self.get_mouse_position() if move_back else None
        try:
            yield move_back
        finally:
            if original is not None:
                self._set_mouse_pos(*original)

    def get_mouse_position(self) -> tuple[int, int]:
        """获取鼠标当前位置

        Returns:
            tuple: 当前鼠标位置的元组 (x, y)，锁屏时返回 (0, 0)
        """
        try:
            return win32api.GetCursorPos()
        except PyWinTypesError:
            log.debug("获取鼠标位置失败（可能锁屏），返回 (0, 0)")
            return (0, 0)

    def cursor_inside(self, position: Point) -> bool:
        left, top, right, bottom = self.window().rect(True)
        return left <= position[0] <= right and top <= position[1] <= bottom


class ForegroundInput(WindowsInput, Wheel):
    pyautogui.FAILSAFE = False

    def pos_offset(self, point: Point) -> Point:
        left, top, _, _ = self.window().rect(True)
        return point[0] + left, point[1] + top

    def perform(self, stroke: Stroke) -> None:
        if stroke.instant_tap:
            pyautogui.click(*self.pos_offset(stroke.start))
            return
        pyautogui.moveTo(*self.pos_offset(stroke.start))
        super().perform(stroke)

    def down(self, point: Point) -> None:
        pyautogui.mouseDown(_pause=False)

    def move(self, point: Point) -> None:
        pyautogui.moveTo(*self.pos_offset(point), _pause=False)

    def up(self, point: Point) -> None:
        pyautogui.mouseUp()

    def wheel(self, direction: int) -> None:
        pyautogui.scroll(direction)

    def move_cursor(self, point: Point, move_back: bool) -> bool:
        original = self.get_mouse_position() if move_back else None
        pyautogui.moveTo(*point)
        if original is not None:
            self._set_mouse_pos(*original)
        return True

    def _set_mouse_pos(self, x: int, y: int) -> None:
        pyautogui.moveTo(x, y)

    def press(self, key: Key) -> None:
        pyautogui.press(key.value)

    def type_text(self, text: str) -> None:
        """将 `text` 粘贴到前台窗口。仅用于前台操作，内部使用 `pyperclip.copy` + Ctrl+V，
        在 `pyperclip.copy` 失败时回退到直接打字。"""
        if not text:
            log.warning("未提供要粘贴的文本")
            return
        try:
            pyperclip.copy(text)
        except Exception:
            try:
                pyautogui.typewrite(text)
                return
            except Exception:
                log.error("pyautogui 直接输入失败")
                return
        pyautogui.hotkey("ctrl", "v")


@dataclass
class MessageInput(WindowsInput):
    use_post_message: bool
    mouse_down_duration: Callable[[], float]

    def _send_message(self, hwnd: int, message: int, wparam: int, lparam: int) -> None:
        send = win32gui.PostMessage if self.use_post_message else win32gui.SendMessage
        send(hwnd, message, wparam, lparam)

    @staticmethod
    def _make_key_lparam(vk: int, key_up: bool = False) -> int:
        """构造 WM_KEYDOWN/UP 的正确 lParam。

        Unity 6+ 会校验 scan code 和 extended flag，
        固定 0x00000001 / 0xC0000001 的消息会被忽略。
        """
        scan = win32api.MapVirtualKey(vk, 0) & 0xFF
        extended = vk in EXTENDED_KEY_VKS
        lparam = 1 | (scan << 16)
        if extended:
            lparam |= 1 << 24
        if key_up:
            lparam |= (1 << 30) | (1 << 31)
        return lparam

    @staticmethod
    def _make_key_wparam(vk: int) -> int:
        return MESSAGE_KEY_WPARAMS.get(vk, vk)

    def _restore_minimized(self, delay: float) -> None:
        if self.window().isMinimized:
            self.window().set_window_transparent()
            self.window().restore()
            sleep(delay)

    def set_active(self) -> None:
        hwnd = self.window().hwnd
        if not hwnd:
            log.error("未初始化hwnd")
            return
        self._restore_minimized(0.5)
        self._send_message(hwnd, win32con.WM_ACTIVATE, win32con.WA_ACTIVE, 0)

    def _send_button(self, message: int, point: Point) -> None:
        x, y = point
        position = win32api.MAKELONG(int(x), int(y))
        self._send_message(self.window().hwnd, message, 0, position)

    def perform(self, stroke: Stroke) -> None:
        if self._activate_first:
            self.set_active()
        self.move(stroke.start)
        if not self._activate_first:
            self.set_active()
        super().perform(stroke)

    def down(self, point: Point) -> None:
        self._send_button(win32con.WM_LBUTTONDOWN, point)
        sleep(0.02 + self.mouse_down_duration() if self.use_post_message else 0.01)

    def up(self, point: Point) -> None:
        self._send_button(win32con.WM_LBUTTONUP, point)
        sleep(0.02 if self.use_post_message else 0.01)

    def press(self, key: Key) -> None:
        self.set_active()
        hwnd = self.window().hwnd
        vk = key_list[key]
        wparam = self._make_key_wparam(vk)
        self._send_message(hwnd, win32con.WM_KEYDOWN, wparam, self._make_key_lparam(vk))
        self._send_message(hwnd, win32con.WM_KEYUP, wparam, self._make_key_lparam(vk, key_up=True))

    def type_text(self, text: str) -> None:
        if not text:
            log.warning("未提供要粘贴的文本")
            return
        hwnd = self.window().hwnd
        if not hwnd:
            log.warning("未获取窗口句柄")
            return
        try:
            for char in text:
                self._send_message(hwnd, win32con.WM_CHAR, ord(char), 0)
                sleep(0.01)
        except Exception as e:
            log.debug(f"通过 WM_CHAR 输入文本失败: {e}")

    def _set_mouse_pos(self, x: int, y: int):
        """将鼠标移动到指定位置（绝对于屏幕坐标）

        Args:
            x (int): x坐标
            y (int): y坐标
        """
        try:
            win32api.SetCursorPos((x, y))
        except PyWinTypesError as e:
            # 奇怪的权限冲突 (183:当文件已存在时，无法创建该文件。)
            # 偶尔出现不影响使用

            log.debug(f"鼠标移动失败: {e}")
            try:
                pyautogui.moveTo(x, y)
            except Exception as e:
                log.error(f"鼠标移动失败: {type(e)}: {e}")


class BackgroundInput(MessageInput):
    def move(self, point: Point) -> None:
        left, top, _, _ = self.window().rect(True)
        self._set_mouse_pos(left + int(point[0]), top + int(point[1]))

    def move_cursor(self, point: Point, move_back: bool) -> bool:
        # stacklevel=4 让日志的文件和行号指向调用 mouse_to_blank 的任务。
        if move_back and not self.cursor_inside(self.get_mouse_position()):
            log.debug("当前鼠标位置不在游戏窗口内，取消移动到空白", stacklevel=4)
            return False
        self._set_mouse_pos(int(point[0]), int(point[1]))
        log.debug("鼠标移动到空白，避免遮挡", stacklevel=4)
        return True


@dataclass
class WindowMoveInput(MessageInput):
    free_position: Callable[[], bool]

    def move_cursor(self, point: Point, move_back: bool) -> bool:
        if not self.window().isActive:
            return False
        current = self.get_mouse_position()
        target = int(point[0]), int(point[1])
        if current == target or not self.cursor_inside(current):
            return False
        self._set_mouse_pos(*target)
        return True

    @contextmanager
    def _position(self, move_back: bool) -> Iterator[bool]:
        # 最小化时的窗口坐标不能用于复位。下拉沿用先激活窗口时的等待时间。
        self._restore_minimized(0.5 if self._activate_first else 0.1)
        original = self.window().rect()[:2]
        try:
            yield False
        finally:
            self.window().set_window_pos(*original)

    def move(self, point: Point) -> None:
        x, y = point
        hwnd = self.window().hwnd
        mouse_pos = self.get_mouse_position()
        x = int(x)
        y = int(y)

        if self.free_position():
            dx, dy = self.window().client_to_window(0, 0)
        else:
            dx = 0
            dy = 0
        try:
            win32gui.SetWindowPos(
                hwnd,
                None,
                mouse_pos[0] - x + dx,
                mouse_pos[1] - y + dy,
                0,
                0,
                win32con.SWP_NOSIZE
                | win32con.SWP_NOZORDER
                | win32con.SWP_NOACTIVATE
                | win32con.SWP_NOSENDCHANGING
                | win32con.SWP_NOREDRAW,
            )
        except Exception as e:
            log.error(f"窗口移动点击时移动窗口失败: {e}")
