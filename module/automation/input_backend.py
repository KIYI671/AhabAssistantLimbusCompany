from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass

from module.automation.gestures import AdbGestures, Gestures, MumuGestures, WindowsGestures
from module.automation.input_handlers.simulator.mumu_control import MumuControl
from module.automation.input_handlers.simulator.simulator_control import SimulatorControl
from module.config import cfg
from module.controller.adb.input import AdbInput
from module.controller.input import Cursor, Device, Point, Wheel
from module.controller.mumu.input import MumuInput
from module.controller.win32.input import BackgroundInput, ForegroundInput, WindowMoveInput
from module.game_and_screen import screen
from module.logger import log


@dataclass(frozen=True, slots=True)
class InputBackend:
    device: Device
    gestures: Gestures
    restore_by_default: bool = False
    blank_jitter: int = 10
    pause_between_blank_taps: bool = False

    def _should_restore(self, move_back: bool | None) -> bool:
        return self.restore_by_default if move_back is None else move_back

    def position(self, move_back: bool | None, *, activate_first: bool = False) -> AbstractContextManager[bool]:
        if isinstance(self.device, Cursor):
            return self.device.preserve_position(self._should_restore(move_back), activate_first=activate_first)
        return nullcontext(False)

    def move_cursor(self, point: Point, move_back: bool | None) -> bool:
        return isinstance(self.device, Cursor) and self.device.move_cursor(point, self._should_restore(move_back))

    def wheel(self, direction: int) -> bool:
        if not isinstance(self.device, Wheel):
            return False
        self.device.wheel(direction)
        return True


def select_input() -> InputBackend | None:
    if cfg.simulator:
        if cfg.simulator_type == 0:
            device = MumuControl.connection_device
            if device is not None:
                log.debug("使用MuMu模拟器输入模块")
                return InputBackend(MumuInput(device), MumuGestures(), blank_jitter=0)
        else:
            connection = SimulatorControl.connection_device
            if connection is not None:
                log.debug("使用基于PyMiniTouch的通用模拟器输入模块")
                return InputBackend(AdbInput(connection), AdbGestures(), pause_between_blank_taps=True)
        # 导入 auto 时模拟器可能还没连接，此时不能把操作发给 Windows。
        return None

    def window():
        return screen.handle

    def mouse_down_duration() -> float:
        return cfg.config.mouse_down_duration

    if cfg.win_input_type == "foreground":
        log.debug("使用前台点击模块")
        return InputBackend(ForegroundInput(window), WindowsGestures())
    if cfg.win_input_type == "window_move":
        log.debug("使用基于窗口移动的后台点击模块")
        device = WindowMoveInput(
            window, cfg.config.use_post_message, mouse_down_duration, lambda: cfg.set_win_position == "free"
        )
        return InputBackend(device, WindowsGestures(move_window=True))
    log.debug("使用后台点击模块")
    device = BackgroundInput(window, cfg.config.use_post_message, mouse_down_duration)
    return InputBackend(device, WindowsGestures(tap_hold=0.03), restore_by_default=True)
