from abc import ABC, abstractmethod
from collections.abc import Iterator
from math import ceil
from time import monotonic, sleep

from module.controller.input import Point, Stroke


def sample(stroke: Stroke, step: float = 0.01) -> Iterator[tuple[float, Point | None]]:
    """
    将 `stroke` 按时间采样为 `(offset, point)` 序列。

    `offset` 是从按下起算的累计秒数，`point` 是该时刻的目标截图像素坐标，最后一项的 `point` 为 None 表示抬起触点。未指定 `Segment.steps` 时按 `step` 秒切分。
    """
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
    """
    提供按真实时间表播放 `Stroke` 的触控基类。

    按从按下起的累计时间等待发送，避免发送耗时累积成延迟；中途出错也会抬起触点。
    """

    step = 0.01

    @abstractmethod
    def down(self, point: Point) -> None: ...

    @abstractmethod
    def move(self, point: Point) -> None: ...

    @abstractmethod
    def up(self, point: Point) -> None:
        """
        在 `point` 处抬起触点。

        `point` 是最后一次送达的截图像素坐标，Win32 后台和移窗发抬起消息时需要它。
        """

    def perform(self, stroke: Stroke) -> None:
        current = stroke.start
        # 出错也要抬起，否则游戏会一直处于按住状态。
        try:
            self.down(current)
            start = monotonic()
            for at, point in sample(stroke, self.step):
                # 按从按下起的累计时间等待，发送耗时不会累积成延迟。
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
