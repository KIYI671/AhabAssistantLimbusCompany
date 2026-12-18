import re
from dataclasses import dataclass

__all__ = ["TouchDeviceError", "TouchGeometry", "TouchScreen", "parse_wm_size", "select_display_touchscreen"]

DEFAULT_DISPLAY_ID = 0

READER_DEVICE = re.compile(r"^  Device -?\d+: (.+?)\s*$")
EVENT_HUB_DEVICE = re.compile(r"^    -?\d+: (.+?)(?: \(aka device .*\))?\s*$")
EVENT_HUB_PATH = re.compile(r"^      Path: (\S+)")
# Android 11 及以前写 touchScreen，Android 12 起 TouchInputMapper 用 enum_string 写 TOUCH_SCREEN
TOUCH_SCREEN = re.compile(r"DeviceType: (?:touchScreen|TOUCH_SCREEN)$", re.MULTILINE)
VIEWPORT = re.compile(r"Viewport(?: \w+)?: displayId=(-?\d+),.*?orientation=(\d)")
WM_SIZE = re.compile(r"(Physical|Override) size: (\d+)x(\d+)")


class TouchDeviceError(RuntimeError):
    """无法确定当前画面对应的触控设备或坐标换算参数。"""


@dataclass(frozen=True)
class TouchScreen:
    name: str
    path: str
    orientation: int


@dataclass(frozen=True)
class ReaderTouchScreen:
    name: str
    display_id: int | None
    orientation: int | None


def section(dumpsys_input: str, title: str) -> list[str]:
    lines = dumpsys_input.replace("\r\n", "\n").split("\n")
    start = next((i + 1 for i, line in enumerate(lines) if line.startswith(title)), None)
    if start is None:
        return []
    end = next((i for i in range(start, len(lines)) if lines[i] and not lines[i].startswith(" ")), len(lines))
    return lines[start:end]


def reader_touchscreens(dumpsys_input: str) -> list[ReaderTouchScreen]:
    screens = []
    block: list[str] = []
    for line in [*section(dumpsys_input, "Input Reader State"), "  Device end:"]:
        if block and not line.startswith("    "):
            text = "\n".join(block)
            if TOUCH_SCREEN.search(text):
                viewport = VIEWPORT.search(text)
                display_id, orientation = map(int, viewport.groups()) if viewport else (None, None)
                screens.append(ReaderTouchScreen(block[0], display_id, orientation))
            block = []
        if match := READER_DEVICE.match(line):
            block = [match[1]]
        elif block:
            block.append(line)
    return screens


def event_paths(dumpsys_input: str) -> dict[str, list[str]]:
    paths: dict[str, list[str]] = {}
    name = None
    for line in section(dumpsys_input, "Event Hub State"):
        if match := EVENT_HUB_DEVICE.match(line):
            name = match[1]
        elif name is not None and (match := EVENT_HUB_PATH.match(line)):
            paths.setdefault(name, []).append(match[1])
            name = None
    return paths


def select_display_touchscreen(dumpsys_input: str, display_id: int = DEFAULT_DISPLAY_ID) -> TouchScreen:
    """从 ``dumpsys input`` 中找出绑定到指定显示的唯一触控屏及其 ``/dev/input`` 路径。"""
    screens = reader_touchscreens(dumpsys_input)
    bound = [screen for screen in screens if screen.display_id == display_id]
    found = ", ".join(f"{screen.name}(displayId={screen.display_id})" for screen in screens) or "无"
    if len(bound) != 1:
        raise TouchDeviceError(
            f"无法确定显示 {display_id} 对应的触控设备：找到 {len(bound)} 个绑定的触控屏，全部触控屏为 {found}"
        )
    screen = bound[0]
    paths = event_paths(dumpsys_input).get(screen.name, [])
    if len(paths) != 1:
        raise TouchDeviceError(f"无法确定触控设备 {screen.name} 的输入路径，dumpsys input 中找到 {paths or '无'}")
    return TouchScreen(screen.name, paths[0], screen.orientation)


def parse_wm_size(output: str) -> tuple[int, int]:
    """解析 ``wm size``，有 Override 时以它为准。"""
    sizes = {kind: (int(width), int(height)) for kind, width, height in WM_SIZE.findall(output)}
    size = sizes.get("Override") or sizes.get("Physical")
    if size is None:
        raise TouchDeviceError(f"无法解析 wm size 输出: {output.strip()!r}")
    return size


@dataclass(frozen=True)
class TouchGeometry:
    """把当前画面上的像素坐标换算成触控设备的原始坐标。

    ``natural_*`` 是 ``wm size`` 给出的自然方向尺寸，``orientation`` 是 Surface.ROTATION_* (0~3)，
    ``touch_max_*`` 是触控设备上报的坐标上限。换算与 Android InputReader 的 TouchInputMapper 互逆。
    """

    natural_width: int
    natural_height: int
    orientation: int
    touch_max_x: int
    touch_max_y: int

    @property
    def display_size(self) -> tuple[int, int]:
        if self.orientation % 2:
            return self.natural_height, self.natural_width
        return self.natural_width, self.natural_height

    def clamp(self, x: float, y: float) -> tuple[float, float]:
        width, height = self.display_size
        return min(max(x, 0), width - 1), min(max(y, 0), height - 1)

    def to_touch(self, x: float, y: float) -> tuple[int, int]:
        scale_x = (self.touch_max_x + 1) / self.natural_width
        scale_y = (self.touch_max_y + 1) / self.natural_height
        raw_x, raw_y = {
            0: (x * scale_x, y * scale_y),
            1: (self.touch_max_x - y * scale_x, x * scale_y),
            2: (self.touch_max_x - x * scale_x, self.touch_max_y - y * scale_y),
            3: (y * scale_x, self.touch_max_y - x * scale_y),
        }[self.orientation]
        return round(raw_x), round(raw_y)
