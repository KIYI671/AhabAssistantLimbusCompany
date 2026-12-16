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
        self._backend = select_input()
        self.memory_protection = cfg.memory_protection

    def set_pause(self) -> None:
        if self.check_pause():
            self._running.set()
            log.info("继续操作")
        else:
            self._running.clear()
            log.info("操作将在下一次点击时暂停")

    def check_pause(self) -> bool:
        return not self._running.is_set()

    def wait_pause(self) -> None:
        if self.check_pause():
            log.info("AALC 已暂停")
            self._running.wait()
            self._restore_time = time()

    def get_restore_time(self) -> float:
        return self._restore_time

    def suspend_interactions(self) -> None:
        self._interaction_gate.clear()

    def resume_interactions(self) -> None:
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
        with backend.position(move_back):
            for index in range(times):
                if index and pause_between:
                    self.wait_pause()
                backend.device.perform(backend.gestures.tap(point))
        self.wait_pause()
        return True

    def monitor_mouse_click(self, x: float, y: float, times: int = 1) -> bool:
        with self._interaction(monitor=True) as backend:
            return self._click(backend, (x, y), times, None)

    def mouse_click(self, x: float, y: float, times: int = 1, move_back: bool | None = None) -> bool:
        with self._interaction() as backend:
            return self._click(backend, (x, y), times, move_back)

    def mouse_click_blank(self, coordinate: Point = (1, 1), times: int = 1, move_back: bool | None = None) -> bool:
        with self._interaction() as backend:
            x, y = coordinate
            if jitter := backend.blank_jitter:
                x += random.randint(0, jitter)
                y += random.randint(0, jitter)
            return self._click(backend, (x, y), times, move_back, pause_between=backend.pause_between_blank_taps)

    def mouse_to_blank(self, coordinate: Point = (1, 1), move_back: bool | None = None) -> None:
        with self._interaction() as backend:
            if backend.move_cursor(coordinate, move_back):
                self.wait_pause()

    def mouse_scroll(self, direction: int = -3) -> bool:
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
        self._swipe(lambda gestures: gestures.drag((x, y), (x + dx, y + dy), drag_time), move_back)

    def mouse_drag_down(self, x: float, y: float, reverse: int = 1, move_back: bool = True) -> None:
        # 后台下拉要求在移动光标或窗口前激活，其他操作先定位再激活。
        self._swipe(
            lambda gestures: gestures.drag_down((x, y), cfg.set_win_size / 1080, reverse),
            move_back,
            activate_first=True,
        )

    def mouse_drag_link(
        self, position: Sequence[Sequence[float]], drag_time: float | None = None, move_back: bool | None = None
    ) -> None:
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
