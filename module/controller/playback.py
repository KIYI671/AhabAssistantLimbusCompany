from abc import ABC, abstractmethod
from collections.abc import Iterator
from math import ceil
from time import monotonic, sleep

from module.controller.input import Point, Stroke


def sample(stroke: Stroke, step: float = 0.01) -> Iterator[tuple[float, Point | None]]:
    """按下后的时间和移动目标，最后一个 None 表示抬起。"""
    elapsed = stroke.hold
    x, y = stroke.start
    for segment in stroke.segments:
        tx, ty = segment.to
        duration = max(0, segment.duration)
        count = segment.steps or max(1, ceil(duration / step))
        for index in range(1, count):
            ratio = index / count
            yield elapsed + duration * ratio, (x + (tx - x) * ratio, y + (ty - y) * ratio)
        elapsed += duration
        yield elapsed, segment.to
        elapsed += segment.pause
        x, y = tx, ty
    yield elapsed, None


class RealtimeTouch(ABC):
    step = 0.01

    @abstractmethod
    def down(self, point: Point) -> None: ...

    @abstractmethod
    def move(self, point: Point) -> None: ...

    @abstractmethod
    def up(self, point: Point) -> None: ...

    def perform(self, stroke: Stroke) -> None:
        current = stroke.start
        try:
            self.down(current)
            start = monotonic()
            for at, point in sample(stroke, self.step):
                remaining = start + at - monotonic()
                if remaining > 0:
                    sleep(remaining)
                if point is not None:
                    self.move(point)
                    current = point
        finally:
            self.up(current)
        if stroke.after_release:
            sleep(stroke.after_release)
