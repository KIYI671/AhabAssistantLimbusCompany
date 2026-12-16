import random
import threading
from collections.abc import Callable, Iterator, Sequence
from contextlib import contextmanager
from time import time

from module.automation.gestures import Gestures
from module.automation.input_backend import InputBackend, select_input
from module.config import cfg
from module.controller.input import Device, Key, Point, Stroke
from module.logger import log

GATE_WAIT_TIMEOUT = 30.0


class Interactions:
    """
    统一调度任务的点击、滑动、滚轮与按键输入，并管理输入锁、手动暂停和监控挂起。

    手动暂停、挂起和输入锁属于本类，`init_input` 重选设备时会保留这些状态。
    """

    def __init__(self) -> None:
        self._input_lock = threading.RLock()
        self._interaction_gate = threading.Event()
        self._interaction_gate.set()
        self._running = threading.Event()
        self._running.set()
        self._restore_time = 0.0
        self.init_input()

    @property
    def input_handler(self) -> Device | None:
        backend = self._backend
        return backend.device if backend is not None else None

    def init_input(self) -> None:
        """
        根据当前配置重新选择输入后端，并保留现有的暂停、挂起和输入锁状态。
        """
        self._backend = select_input()
        self.memory_protection = cfg.memory_protection

    def set_pause(self) -> None:
        """
        设置暂停状态
        """
        if self.check_pause():
            self._running.set()
            log.info("继续操作")
        else:
            self._running.clear()
            log.info("操作将在下一次点击时暂停")

    def check_pause(self) -> bool:
        """
        检查是否处于暂停状态

        Returns:
            bool: 是否处于暂停状态
        """
        return not self._running.is_set()

    def wait_pause(self) -> None:
        """
        当处于暂停状态时堵塞的进行等待
        """
        if self.check_pause():
            log.info("AALC 已暂停")
            self._running.wait()
            self._restore_time = time()

    def get_restore_time(self) -> float:
        return self._restore_time

    def suspend_interactions(self) -> None:
        """
        挂起普通任务输入，直到调用 `resume_interactions` 或等待超时。

        由 RetryMonitor 在处理重试弹窗期间调用，避免任务的点击和弹窗处理交错。
        """
        self._interaction_gate.clear()

    def resume_interactions(self) -> None:
        """
        恢复业务线程点击。
        """
        self._interaction_gate.set()

    @contextmanager
    def _interaction(self, *, monitor: bool = False) -> Iterator[InputBackend]:
        while True:
            # 等锁时监控可能暂停业务，拿到锁后要再检查。监控卡住时仍让任务走到重试超时。
            ready = monitor or self._interaction_gate.wait(timeout=GATE_WAIT_TIMEOUT)
            with self._input_lock:
                if monitor or not ready or self._interaction_gate.is_set():
                    # init_input 可以在操作中途重选。生成轨迹、发送和复位要使用同一次选择。
                    backend = self._backend
                    if backend is None:
                        raise ConnectionError("模拟器尚未连接，无法执行输入操作")
                    yield backend
                    return

    def _click(
        self, backend: InputBackend, point: Point, times: int, move_back: bool | None, *, pause_between: bool = False
    ) -> bool:
        if times <= 0:
            return True
        x, y = point
        log.debug(f"点击位置:({x},{y})")
        # 连点整组共用一次复位，移窗输入只能在整组结束后把窗口移回。
        with backend.position(move_back):
            for index in range(times):
                if index and pause_between:
                    self.wait_pause()
                backend.device.perform(backend.gestures.tap(point))
        # 多次点击执行很快所以暂停放到循环外
        self.wait_pause()
        return True

    def monitor_mouse_click(self, x: float, y: float, times: int = 1) -> bool:
        """
        以监控通道点击截图像素 `(x, y)`，供 RetryMonitor 处理重试弹窗使用。

        不受 `suspend_interactions` 挂起阻塞，仍通过输入锁与普通操作互斥。
        """
        with self._interaction(monitor=True) as backend:
            return self._click(backend, (x, y), times, None)

    def mouse_click(self, x: float, y: float, times: int = 1, move_back: bool | None = None) -> bool:
        """
        在截图像素 `(x, y)` 点击 `times` 次。

        `move_back` 为 None 时按当前后端的默认复位策略处理；连点整组共用一次复位。
        """
        with self._interaction() as backend:
            return self._click(backend, (x, y), times, move_back)

    def mouse_click_blank(self, coordinate: Point = (1, 1), times: int = 1, move_back: bool | None = None) -> bool:
        """
        点击截图像素 `coordinate` 附近的空白位置 `times` 次。

        按后端配置在 `coordinate` 上叠加随机偏移，并在需要时于连点之间检查暂停。
        """
        with self._interaction() as backend:
            x, y = coordinate
            if jitter := backend.blank_jitter:
                x += random.randint(0, jitter)
                y += random.randint(0, jitter)
            return self._click(backend, (x, y), times, move_back, pause_between=backend.pause_between_blank_taps)

    def mouse_to_blank(self, coordinate: Point = (1, 1), move_back: bool | None = None) -> None:
        """
        将光标移到屏幕坐标 `coordinate`，避免光标挡住要识别的画面。

        `coordinate` 是屏幕坐标，不是截图坐标；仅在支持 `Cursor` 的后端上生效。
        """
        with self._interaction() as backend:
            if backend.move_cursor(coordinate, move_back):
                self.wait_pause()

    def mouse_scroll(self, direction: int = -3) -> bool:
        """
        按 `direction` 的正负滚动滚轮：正值向上滚，拉近界面；负值向下滚，远离界面。

        当前后端不支持 `Wheel`（如触控设备）时返回 False。
        """
        with self._interaction() as backend:
            return backend.wheel(direction)

    def _swipe(
        self,
        build: Callable[[Gestures], Stroke | None],
        move_back: bool | None,
        *,
        activate_first: bool = False,
        scroll: bool = False,
    ) -> None:
        with self._interaction() as backend:
            stroke = build(backend.gestures)
            if stroke is None:
                return
            with backend.position(move_back, activate_first=activate_first) as restored:
                if scroll:
                    backend.scroll(stroke)
                else:
                    backend.device.perform(stroke)
            # 滑动只在光标复位后检查暂停。等待期间仍持有输入锁。
            if restored:
                self.wait_pause()

    def mouse_drag(
        self, x: float, y: float, drag_time: float | None = None, dx: float = 0, dy: float = 0, move_back: bool = True
    ) -> None:
        """
        从截图像素 `(x, y)` 按偏移 `(dx, dy)` 拖动。

        普通拖拽会在终点停留后再抬起，用于确实需要“拖住”的场景。`drag_time` 单位为秒，为 None 时使用当前后端默认值。
        """
        self._swipe(lambda gestures: gestures.drag((x, y), (x + dx, y + dy), drag_time), move_back)

    def mouse_drag_down(self, x: float, y: float, reverse: int = 1, move_back: bool = True) -> None:
        """
        从截图像素 `(x, y)` 执行竖直下拉或上拉，用于镜牢选主题包和纽本滚动关卡列表。

        `reverse` 是距离倍数而非布尔开关，正数向下、负数向上；距离按当前分辨率相对 1080p 缩放。
        """
        # 后台和移窗下拉要求先激活窗口再定位，其他操作先定位再激活。
        self._swipe(
            lambda gestures: gestures.drag_down((x, y), cfg.set_win_size / 1080, reverse),
            move_back,
            activate_first=True,
        )

    def mouse_drag_link(
        self, position: Sequence[Sequence[float]], drag_time: float | None = None, move_back: bool | None = None
    ) -> None:
        """
        按 `position` 中的截图像素点依次连线滑动，用于战斗中把技能连成一线。

        `drag_time` 为单段连接耗时（秒），为 None 时使用当前后端默认值。
        """
        self._swipe(lambda gestures: gestures.link([(p[0], p[1]) for p in position], drag_time), move_back)

    def mouse_swipe_for_scroll(
        self,
        x: float,
        y: float,
        duration: float = 0.3,
        dx: float = 0,
        dy: float = 0,
        move_back: bool = True,
        *,
        precise: bool = False,
    ) -> None:
        """
        从截图像素 `(x, y)` 按偏移 `(dx, dy)` 滑动滚动列表，`duration` 单位为秒。手势按下后快速脱离长按判定区域；蓝叠例外，改发匀速的原生 `input swipe`，原因见 `select_input`。

        `precise` 只在编队页滚动队伍列表时为真（复位到顶部、按顺序翻页、按队名翻页），目前只有 MuMu 区分它。
        """
        self._swipe(
            lambda gestures: gestures.scroll(
                (x, y), (dx, dy), duration, precise=precise, scale=cfg.set_win_size / 1080
            ),
            move_back,
            scroll=True,
        )

    def key_press(self, key: str) -> None:
        with self._interaction() as backend:
            backend.device.press(Key(key.lower()))

    def input_text(self, text: str) -> None:
        with self._interaction() as backend:
            backend.device.type_text(text)
