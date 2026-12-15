import re
from dataclasses import dataclass

DEFAULT_DISPLAY_ID = 0

_READER_DEVICE = re.compile(r"^  Device -?\d+: (.+?)\s*$")
_EVENT_HUB_DEVICE = re.compile(r"^    -?\d+: (.+?)(?: \(aka device .*\))?\s*$")
_EVENT_HUB_PATH = re.compile(r"^      Path: (\S+)")
_VIEWPORT = re.compile(r"Viewport(?: \w+)?: displayId=(-?\d+),.*?orientation=(?:ROTATION_)?(\d+)")


class TouchDeviceError(RuntimeError):
    """无法确定当前画面对应的触控设备。"""


@dataclass(frozen=True)
class TouchScreen:
    name: str
    path: str
    orientation: int


@dataclass(frozen=True)
class _ReaderTouchScreen:
    name: str
    display_id: int | None
    orientation: int


def _section(dumpsys_input: str, title: str) -> list[str]:
    lines = dumpsys_input.replace("\r\n", "\n").split("\n")
    try:
        start = lines.index(title) + 1
    except ValueError:
        return []
    end = next((i for i in range(start, len(lines)) if lines[i] and not lines[i].startswith(" ")), len(lines))
    return lines[start:end]


def _reader_touchscreens(dumpsys_input: str) -> list[_ReaderTouchScreen]:
    screens = []
    block: list[str] = []
    for line in [*_section(dumpsys_input, "Input Reader State:"), "  Device end:"]:
        if block and not line.startswith("    "):
            text = "\n".join(block)
            if "DeviceType: touchScreen" in text:
                viewport = _VIEWPORT.search(text)
                display_id, orientation = (int(viewport[1]), int(viewport[2])) if viewport else (None, 0)
                screens.append(
                    _ReaderTouchScreen(block[0], display_id, orientation // 90 if orientation > 3 else orientation)
                )
            block = []
        if match := _READER_DEVICE.match(line):
            block = [match[1]]
        elif block:
            block.append(line)
    return screens


def _event_paths(dumpsys_input: str) -> dict[str, list[str]]:
    paths: dict[str, list[str]] = {}
    name = None
    for line in _section(dumpsys_input, "Event Hub State:"):
        if match := _EVENT_HUB_DEVICE.match(line):
            name = match[1]
        elif name is not None and (match := _EVENT_HUB_PATH.match(line)):
            paths.setdefault(name, []).append(match[1])
            name = None
    return paths


def select_display_touchscreen(dumpsys_input: str, display_id: int = DEFAULT_DISPLAY_ID) -> TouchScreen:
    """从 ``dumpsys input`` 中找出绑定到指定显示的唯一触控屏及其 ``/dev/input`` 路径。"""
    screens = _reader_touchscreens(dumpsys_input)
    bound = [screen for screen in screens if screen.display_id == display_id]
    found = ", ".join(f"{screen.name}(displayId={screen.display_id})" for screen in screens) or "无"
    if len(bound) != 1:
        raise TouchDeviceError(
            f"无法确定显示 {display_id} 对应的触控设备：找到 {len(bound)} 个绑定的触控屏，全部触控屏为 {found}"
        )
    screen = bound[0]
    paths = _event_paths(dumpsys_input).get(screen.name, [])
    if len(paths) != 1:
        raise TouchDeviceError(f"无法确定触控设备 {screen.name} 的输入路径，dumpsys input 中找到 {paths or '无'}")
    return TouchScreen(screen.name, paths[0], screen.orientation)
