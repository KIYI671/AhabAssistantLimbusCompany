from itertools import pairwise
from math import hypot
from typing import NamedTuple

import numpy as np

from module.controller.input import Point, Segment, Stroke


class ScrollBrake(NamedTuple):
    """
    描述滚动手势末尾的减速停顿参数，用于减少快速甩动后抬手带来的惯性。

    `distance` 为末尾减速段的像素距离，`duration` 为减速段耗时（秒），`hold` 为到达终点后抬手前的停留时间（秒）。
    """

    distance: float
    duration: float
    hold: float


def scroll_swipe(
    start: Point,
    delta: Point,
    duration: float,
    *,
    escape_distance: float = 30,
    escape_duration: float = 0.01,
    brake: ScrollBrake | None = None,
) -> Stroke:
    """
    生成从 `start` 位移 `delta` 的列表滚动轨迹，坐标单位为像素，时间单位为秒。

    起步先在 `escape_duration` 内移出 `escape_distance`，尽快越过长按判定，避免编队列表进入排序；提供 `brake` 时在末尾追加减速停顿段以减少惯性。
    """
    x, y = start
    dx, dy = delta
    duration = max(0, duration)
    # 小数起点会让终点减起点略大于实际位移，在起步阈值处多发一次移动。
    distance = hypot(dx, dy)
    end = (x + dx, y + dy)
    if distance == 0:
        return Stroke(start)
    if distance <= escape_distance:
        return Stroke(start, (Segment(end, duration),))

    # 起步要尽快离开长按判定区域，否则编队列表会触发排序。
    ratio = escape_distance / distance
    initial = (x + dx * ratio, y + dy * ratio)
    initial_duration = min(escape_duration, duration)
    initial_move = Segment(initial, initial_duration)
    remaining = duration - initial_duration
    if brake is None:
        return Stroke(start, (initial_move, Segment(end, remaining)))

    if distance <= escape_distance + brake.distance:
        # 起步和减速段重叠时合并剩余时间，避免反向拖动。
        return Stroke(start, (initial_move, Segment(end, remaining + brake.duration, brake.hold)))
    ratio = brake.distance / distance
    slow_at = (end[0] - dx * ratio, end[1] - dy * ratio)
    return Stroke(start, (initial_move, Segment(slow_at, remaining), Segment(end, brake.duration, brake.hold)))


def random_normal_distribution(a, b, n=5):
    output = np.mean(np.random.uniform(a, b, size=n))
    return output


def random_theta():
    theta = np.random.uniform(0, 2 * np.pi)
    return np.array([np.sin(theta), np.cos(theta)])


def random_rho(dis):
    return random_normal_distribution(-dis, dis)


def insert_swipe(p0, p3, speed=15, min_distance=10) -> list[Point]:
    """
    从起点到终点插入路径点。
    首先生成三次贝塞尔曲线，取点时起止两端较密、中段较疏。

    参数：
        p0：起点。
        p3：终点。
        速度：平均移动速度，每 10 毫秒的像素数。
        min_distance：相邻两点的最小间距（像素），更近的点会被滤掉。

    返回：
        list[Point]：点列表。

    例子：
        > insert_swipe（（400， 400）， （600， 600）， 20）
        [(400, 400), (406, 406), (416, 415), (429, 428), (444, 442), (462, 459), (481, 478), (504, 500), (527, 522),
        (545, 540), (560, 557), (573, 570), (584, 582), (592, 590), (597, 596), (600, 600)]
    """
    p0 = np.array(p0)
    p3 = np.array(p3)

    # Random control points in Bézier curve
    distance = np.linalg.norm(p3 - p0)
    p1 = 2 / 3 * p0 + 1 / 3 * p3 + random_theta() * random_rho(distance * 0.1)
    p2 = 1 / 3 * p0 + 2 / 3 * p3 + random_theta() * random_rho(distance * 0.1)

    # Random `t` on Bézier curve, sparse in the middle, dense at start and end
    segments = max(int(distance / speed) + 1, 5)
    lower = random_normal_distribution(-85, -60)
    upper = random_normal_distribution(80, 90)
    theta = np.arange(lower + 0.0, upper + 0.0001, (upper - lower) / segments)
    ts = np.sin(theta / 180 * np.pi)
    ts = np.sign(ts) * abs(ts) ** 0.9
    ts = (ts - min(ts)) / (max(ts) - min(ts))

    # Generate cubic Bézier curve
    points = []
    prev = (-100, -100)
    for t in ts:
        point = p0 * (1 - t) ** 3 + 3 * p1 * t * (1 - t) ** 2 + 3 * p2 * t**2 * (1 - t) + p3 * t**3
        point = point.astype(int).tolist()
        if np.linalg.norm(np.subtract(point, prev)) < min_distance:
            continue

        points.append(point)
        prev = point

    # Delete nearing points
    if len(points[1:]):
        distance = np.linalg.norm(np.subtract(points[1:], points[0]), axis=1)
        mask = np.append(True, distance > min_distance)
        points = np.array(points)[mask].tolist()
        if len(points) <= 1:
            points = [p0, p3]
    else:
        points = [p0, p3]
    return [(x, y) for x, y in points]


def drag_hold(duration: float) -> float:
    return max(0.5, duration * 0.3)


class Gestures:
    """
    将游戏操作转换为设备无关的 `Stroke` 轨迹。

    各后端子类中的数值沿用重构前各自输入实现里的参数。像素距离按 1080p 基准编写，`scale` 是当前分辨率与 1080p 的比例。
    """

    tap_hold = 0.0
    tap_interval = 0.0
    drag_duration = 0.1
    link_duration = 0.1
    scroll_brake: ScrollBrake | None = None

    def tap(self, point: Point) -> Stroke:
        return Stroke(point, hold=self.tap_hold, after_release=self.tap_interval)

    def drag(self, start: Point, end: Point, duration: float | None) -> Stroke:
        duration = self.drag_duration if duration is None else duration
        return Stroke(start, (Segment(end, duration, drag_hold(duration)),))

    def link(self, points: list[Point], duration: float | None) -> Stroke:
        """
        生成战斗中把技能按 `points` 顺序连成一线的滑动轨迹。

        `duration` 为每段连接耗时（秒），为 None 时使用 `link_duration`。
        """
        duration = self.link_duration if duration is None else duration
        return Stroke(points[0], tuple(Segment(point, duration) for point in points[1:]))

    def drag_down(self, start: Point, scale: float, reverse: int) -> Stroke:
        """
        生成竖直下拉或上拉轨迹，用于镜牢选主题包和纽本滚动关卡列表。

        `scale` 是当前分辨率与 1080p 的比例；`reverse` 是距离倍数而非布尔开关，正数向下、负数向上。
        """
        end = start[0], start[1] + int(300 * scale * reverse)
        return self.drag(start, end, 0.4)

    def scroll(self, start: Point, delta: Point, duration: float, *, precise: bool, scale: float) -> Stroke | None:
        """
        生成从 `start` 位移 `delta` 的列表滚动轨迹，位移为零时可返回 None。

        `precise` 只在编队页滚动队伍列表时为真（复位到顶部、按顺序翻页、按队名翻页），目前只有 `MumuGestures` 区分它；`scale` 是当前分辨率与 1080p 的比例。
        """
        return scroll_swipe(start, delta, duration, brake=self.scroll_brake)


class AdbGestures(Gestures):
    drag_duration = 0.2
    link_duration = 0.15


class WindowsGestures(Gestures):
    scroll_brake = ScrollBrake(distance=30, duration=0.5, hold=0.3)

    def __init__(self, *, move_window: bool = False, tap_hold: float = 0) -> None:
        self.tap_hold = tap_hold
        self.pull_distance, self.pull_duration = (500, 0.6) if move_window else (300, 0.4)

    def drag_down(self, start: Point, scale: float, reverse: int) -> Stroke:
        end = start[0], start[1] + int(self.pull_distance * scale * reverse)
        return Stroke(start, (Segment(end, self.pull_duration),))

    def link(self, points: list[Point], duration: float | None) -> Stroke:
        duration = self.link_duration if duration is None else duration
        # 第一段从起点移到起点自己，相当于按下后先在第一个技能上停 `duration` 秒。
        return Stroke(points[0], tuple(Segment(point, duration) for point in points))


def contact_path(
    points: list[Point],
    interval: float,
    hold: float,
    *,
    start_delay: float = 0,
    after_release: float = 0,
) -> Stroke:
    """
    按逐点发送、每点停留 `interval` 秒的节奏将 `points` 拼成 `Stroke`。

    用于复刻重构前 MuMu 逐点发送触点、每点停一下并在末点额外停留 `hold` 秒的节奏，所有时间单位均为秒。
    """
    if len(points) == 1:
        return Stroke(points[0], hold=start_delay + hold, after_release=after_release)
    segments = [Segment(point, pause=interval) for point in points[1:-1]]
    segments.append(Segment(points[-1], pause=interval + hold))
    return Stroke(points[0], tuple(segments), hold=start_delay, after_release=after_release)


class MumuGestures(Gestures):
    tap_hold = 0.015
    tap_interval = 0.035
    link_duration = 0.25

    def drag(self, start: Point, end: Point, duration: float | None) -> Stroke:
        duration = self.drag_duration if duration is None else duration
        points = [start, *insert_swipe(start, end)]
        return contact_path(points, 0.020, drag_hold(duration))

    def drag_down(self, start: Point, scale: float, reverse: int) -> Stroke:
        end = start[0], start[1] + int(300 * scale * reverse)
        points = insert_swipe(start, end, min_distance=10)
        interval = 0.4 / 10
        return contact_path(points, interval, 0.2, start_delay=interval, after_release=0.050)

    def link(self, points: list[Point], duration: float | None) -> Stroke:
        duration = self.link_duration if duration is None else duration
        contacts = [points[0]]
        for start, end in pairwise(points):
            contacts.extend(insert_swipe(start, end, min_distance=10))
        return contact_path(contacts, duration / 10, 0.5, after_release=0.050)

    def scroll(self, start: Point, delta: Point, duration: float, *, precise: bool, scale: float) -> Stroke | None:
        if not precise:
            end = start[0] + delta[0], start[1] + delta[1]
            points = insert_swipe(start, end, speed=8, min_distance=1)
            return contact_path([start, *points], 0.020, 0.200)

        dx, dy = delta
        distance = hypot(dx, dy)
        if not distance:
            return None
        # 先移动一段越过长按判定，否则编队列表会进入排序。
        escape = 60 * scale
        ex, ey = dx / distance * escape, dy / distance * escape
        # 向下复位时终点要留在窗口内，向上滚动时起点要落在可见行上。
        if dy > 0:
            origin = start
            start = start[0] - ex, start[1] - ey
        else:
            origin = start[0] + ex, start[1] + ey
        end = origin[0] + dx, origin[1] + dy
        count = max(int(distance / (8 * scale)), 1)
        # 抬手前重复发送静止触点，抵消列表惯性。
        return Stroke(
            start,
            (Segment(origin, pause=0.1), Segment(end, duration, steps=count)) + (Segment(end, 0.05, steps=1),) * 10,
        )
