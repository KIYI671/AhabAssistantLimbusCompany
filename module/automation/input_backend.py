from collections.abc import Callable
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass

from module.automation.gestures import AdbGestures, Gestures, MumuGestures, WindowsGestures
from module.automation.input_handlers.simulator.mumu_control import MumuControl
from module.automation.input_handlers.simulator.simulator_control import SimulatorControl
from module.config import cfg
from module.controller.adb.input import AdbInput
from module.controller.input import Cursor, Device, Point, Stroke, Wheel
from module.controller.mumu.input import MumuInput
from module.controller.win32.input import BackgroundInput, ForegroundInput, WindowMoveInput
from module.game_and_screen import screen
from module.logger import log


@dataclass(frozen=True, slots=True)
class InputBackend:
    """
    组合当前选中的输入设备、手势参数以及光标和空白点击策略。

    屏蔽设备是否支持 `Cursor`、`Wheel` 可选接口的差异。
    """

    device: Device
    gestures: Gestures
    # 后台输入也会移动真实光标，所以默认复位。
    restore_by_default: bool = False
    blank_jitter: int = 10
    pause_between_blank_taps: bool = False
    # 设置后，列表滚动不再交给 `device.perform`，只取轨迹的起点、终点（截图像素）和总时长（秒）交给它。目前只有蓝叠设置，原因见 `select_input`。
    native_swipe: Callable[[Point, Point, float], None] | None = None

    def _should_restore(self, move_back: bool | None) -> bool:
        return self.restore_by_default if move_back is None else move_back

    def position(self, move_back: bool | None, *, activate_first: bool = False) -> AbstractContextManager[bool]:
        """
        返回光标或窗口位置复位上下文，产出值表示结束时是否复位光标。

        `move_back` 为 None 时沿用 `restore_by_default`；设备不支持 `Cursor` 时返回不执行任何动作的上下文。
        """
        if isinstance(self.device, Cursor):
            return self.device.preserve_position(self._should_restore(move_back), activate_first=activate_first)
        return nullcontext(False)

    def move_cursor(self, point: Point, move_back: bool | None) -> bool:
        """
        将光标移到屏幕坐标 `point`，设备不支持 `Cursor` 时返回 False。
        """
        return isinstance(self.device, Cursor) and self.device.move_cursor(point, self._should_restore(move_back))

    def wheel(self, direction: int) -> bool:
        """
        按 `direction`（正值向上、负值向下）滚动滚轮，设备不支持 `Wheel` 时返回 False。
        """
        if not isinstance(self.device, Wheel):
            return False
        self.device.wheel(direction)
        return True

    def scroll(self, stroke: Stroke) -> None:
        """
        执行 `Gestures.scroll` 生成的列表滚动。

        设置了 `native_swipe` 时，中间的快速起步段和各段时长分配都会丢掉，只保留起点、终点和各段时长之和。
        无位移的滚动仍交给 `device.perform`（ADB 上发 `input tap`），和没有 `native_swipe` 时一致。
        """
        if self.native_swipe is None or stroke.instant_tap:
            self.device.perform(stroke)
            return
        duration = sum(segment.duration for segment in stroke.segments)
        self.native_swipe(stroke.start, stroke.segments[-1].to, duration)


def select_input() -> InputBackend | None:
    """
    按当前配置组装对应的 `InputBackend`。

    配置为模拟器但尚未建立连接时返回 None，不会回退到 Windows 输入。
    """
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
                device = AdbInput(connection)
                # 蓝叠特判：列表滚动改用 Android 原生 `input swipe`，点击、拖动和技能连线仍走 minitouch。
                # 来源是 4a827f51 fix(bluestacks): prevent team list swipe reordering：蓝叠上用 minitouch 滚动编队列表
                # 会误触发队伍的拖拽排序。那次修复只改了蓝叠，其他 ADB 模拟器一直用 minitouch 滚动。
                # 这个问题不是坐标换算造成的，#1110 的 `TouchGeometry` 修不好它：蓝叠横屏时自然方向就是横向（dumpsys 里方向为 0），
                # 4a827f51 之前的 minitouch 路径和现在相比，坐标、起步轨迹（10 ms 内移出 30 px）和整批发送方式都相同。
                # 代价是 `input swipe` 按时长匀速滑动，没有快速起步段。
                # 要删掉这个特判，先在蓝叠里进游戏，确认 minitouch 滚动编队列表不再触发排序。
                # `is_bluestacks` 由 `adb_connect` 按设置里的模拟器类型记录。
                native_swipe = device.swipe if connection.is_bluestacks else None
                return InputBackend(device, AdbGestures(), pause_between_blank_taps=True, native_swipe=native_swipe)
        # 导入 auto 时模拟器可能还没连接，此时不能把操作发给 Windows。
        return None

    # 窗口和按下时长用函数传进去，每次发送时再读：游戏重启后窗口对象会换，设置也可能在运行中修改。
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
