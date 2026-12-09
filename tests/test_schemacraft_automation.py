from __future__ import annotations

import importlib
import sys
import types

import pytest
from PIL import Image


@pytest.fixture
def schemacraft_mod(monkeypatch):
    if "module.ocr" not in sys.modules:
        fake_ocr_mod = types.ModuleType("module.ocr")
        fake_ocr_mod.ocr = types.SimpleNamespace(run=lambda img: types.SimpleNamespace(txts=[], boxes=None))
        monkeypatch.setitem(sys.modules, "module.ocr", fake_ocr_mod)
    return importlib.import_module("tasks.tools.schemacraft")


class _DummyHandle:
    def __init__(self, *, hwnd: int = 12345, active: bool = False, minimized: bool = False, rect=(100, 50, 1380, 770)):
        self.hwnd = hwnd
        self._active = active
        self.isMinimized = minimized
        self._rect = rect
        self.restore_calls = 0
        self.set_foreground_calls = 0

    @property
    def isActive(self) -> bool:
        return self._active

    def init_handle(self, title: str = "LimbusCompany") -> int:
        return self.hwnd

    def restore(self) -> None:
        self.restore_calls += 1
        self.isMinimized = False

    def setForeground(self) -> None:
        self.set_foreground_calls += 1

    def rect(self, client: bool = False) -> tuple[int, int, int, int]:
        return self._rect

    def width(self, client: bool = False) -> int:
        return self._rect[2] - self._rect[0]

    def height(self, client: bool = False) -> int:
        return self._rect[3] - self._rect[1]


class _FakeAuto:
    def __init__(self, *, paused: bool = False):
        self.paused = paused
        self.init_input_calls = 0
        self.check_pause_calls = 0
        self.screenshot_calls = []
        self.clicks = []
        self.drags = []
        self.blanks = []
        self.input_handler = types.SimpleNamespace(is_pause=paused)

    def init_input(self) -> None:
        self.init_input_calls += 1

    def check_pause(self) -> bool:
        self.check_pause_calls += 1
        return self.paused

    def take_screenshot(self, gray: bool = True, *, interval: float | None = None):
        self.screenshot_calls.append((gray, interval))
        return Image.new("RGB", (1280, 720), (0, 0, 0))

    def mouse_click(self, x, y, times=1, move_back=False) -> bool:
        self.clicks.append((x, y))
        return True

    def mouse_drag(self, x, y, drag_time=0.1, dx=0, dy=0, move_back=True) -> None:
        self.drags.append((x, y, drag_time, dx, dy))

    def mouse_scroll(self, direction: int = -3) -> bool:
        raise AssertionError("schemacraft should use mouse_drag instead of mouse_scroll")

    def mouse_to_blank(self, coordinate=(1, 1), move_back=False) -> None:
        self.blanks.append(coordinate)


def _patch_play_env(schemacraft, monkeypatch, handle, fake_auto, *, background_click: bool, win_input_type: str):
    monkeypatch.setattr(schemacraft.cfg, "simulator", False)
    monkeypatch.setattr(schemacraft.cfg, "background_click", background_click)
    monkeypatch.setattr(schemacraft.cfg, "win_input_type", win_input_type)
    monkeypatch.setattr(schemacraft.screen, "handle", handle)
    monkeypatch.setattr(schemacraft.win32gui, "IsWindow", lambda h: h == handle.hwnd)
    monkeypatch.setattr(schemacraft.path_manager, "initialize_paths", lambda reset_eliminations=False: None)
    monkeypatch.setattr(schemacraft, "get_task_stall_timeout", lambda: 90)
    monkeypatch.setattr(schemacraft, "retry", lambda: True)
    monkeypatch.setattr(schemacraft, "auto", fake_auto)


def test_schemacraft_uses_auto_facade_without_direct_low_level_imports(schemacraft_mod):
    assert not hasattr(schemacraft_mod, "ScreenShot")
    assert not hasattr(schemacraft_mod, "Input")
    assert not hasattr(schemacraft_mod, "BackgroundInput")


def test_play_windows_background_uses_auto_without_foreground_wait(schemacraft_mod, monkeypatch):
    handle = _DummyHandle(active=False)
    fake_auto = _FakeAuto()
    _patch_play_env(schemacraft_mod, monkeypatch, handle, fake_auto, background_click=True, win_input_type="background")

    worker = schemacraft_mod.SchemacraftRun()
    statuses = []
    worker.status.connect(statuses.append)
    actions = iter([("点击测试", (1280, 720)), ("测试完成", None)])
    monkeypatch.setattr(worker, "next_action", lambda frame: next(actions))

    waits = 0

    def fake_wait(timeout=None):
        nonlocal waits
        waits += 1
        if waits > 5:
            worker.stop_requested.set()
            return True
        return False

    monkeypatch.setattr(worker.stop_requested, "wait", fake_wait)

    worker._play()

    assert fake_auto.init_input_calls == 1
    assert fake_auto.check_pause_calls == 1
    assert fake_auto.screenshot_calls == [(False, 0), (False, 0)]
    assert handle.set_foreground_calls == 0
    assert fake_auto.clicks == [(640, 360)]
    assert fake_auto.blanks == []
    assert "等待游戏窗口回到前台" not in statuses
    assert statuses[-1] == "测试完成"


def test_play_windows_foreground_uses_auto_and_waits_for_active(schemacraft_mod, monkeypatch):
    handle = _DummyHandle(active=False)
    fake_auto = _FakeAuto()
    _patch_play_env(schemacraft_mod, monkeypatch, handle, fake_auto, background_click=False, win_input_type="foreground")

    worker = schemacraft_mod.SchemacraftRun()
    statuses = []
    worker.status.connect(statuses.append)
    actions = iter([("点击测试", (1280, 720)), ("测试完成", None)])
    monkeypatch.setattr(worker, "next_action", lambda frame: next(actions))

    waits = 0

    def fake_wait(timeout=None):
        nonlocal waits
        waits += 1
        if waits == 1:
            handle._active = True
        elif waits > 5:
            worker.stop_requested.set()
            return True
        return False

    monkeypatch.setattr(worker.stop_requested, "wait", fake_wait)

    worker._play()

    assert fake_auto.init_input_calls == 1
    assert fake_auto.check_pause_calls == 1
    assert handle.set_foreground_calls == 1
    assert "等待游戏窗口回到前台" in statuses
    assert "继续识别游戏画面" in statuses
    assert fake_auto.screenshot_calls == [(False, 0), (False, 0)]
    assert fake_auto.clicks == [(640, 360)]
    assert fake_auto.blanks == [(1060, 85)]


@pytest.mark.parametrize(
    ("steam", "background_click", "win_input_type"),
    [
        (True, False, "foreground"),
        (True, True, "background"),
        (True, True, "window_move"),
        (False, True, "background"),
    ],
)
def test_perform_action_always_uses_auto_mouse_drag_for_scan_map(
    schemacraft_mod, monkeypatch, steam, background_click, win_input_type
):
    handle = _DummyHandle(active=True, rect=(100, 50, 1380, 770))
    fake_auto = _FakeAuto()
    monkeypatch.setattr(schemacraft_mod.cfg, "background_click", background_click)
    monkeypatch.setattr(schemacraft_mod.cfg, "win_input_type", win_input_type)
    monkeypatch.setattr(schemacraft_mod.screen, "handle", handle)
    monkeypatch.setattr(schemacraft_mod, "auto", fake_auto)

    worker = schemacraft_mod.SchemacraftRun()
    worker.perform_action(schemacraft_mod.SCAN_MAP, 1280, 720, steam=steam)
    worker.perform_action(schemacraft_mod.SCAN_MAP_UP, 1280, 720, steam=steam)

    assert fake_auto.drags == [
        (600, 370, 0.3, 0, -360),
        (600, 370, 0.3, 0, 360),
    ]


def test_perform_action_clears_hover_via_auto_mouse_to_blank(schemacraft_mod, monkeypatch):
    handle = _DummyHandle(active=False, rect=(100, 50, 1380, 770))
    fake_auto = _FakeAuto()
    monkeypatch.setattr(schemacraft_mod.screen, "handle", handle)
    monkeypatch.setattr(schemacraft_mod, "auto", fake_auto)

    worker = schemacraft_mod.SchemacraftRun()

    monkeypatch.setattr(schemacraft_mod.cfg, "background_click", True)
    monkeypatch.setattr(schemacraft_mod.cfg, "win_input_type", "background")
    worker.perform_action((1280, 720), 1280, 720, steam=True)
    assert fake_auto.clicks == [(640, 360)]
    assert fake_auto.blanks == []

    handle._active = True
    worker.perform_action((1280, 720), 1280, 720, steam=True)
    assert fake_auto.blanks == [(1060, 85)]

    handle._active = False
    monkeypatch.setattr(schemacraft_mod.cfg, "background_click", False)
    monkeypatch.setattr(schemacraft_mod.cfg, "win_input_type", "foreground")
    worker.perform_action((1280, 720), 1280, 720, steam=True)
    assert fake_auto.blanks == [(1060, 85), (1060, 85)]

    worker.perform_action((1280, 720), 1280, 720, steam=False)
    assert fake_auto.blanks == [(1060, 85), (1060, 85)]


@pytest.mark.parametrize(
    ("win_input_type", "background_click"),
    [
        ("foreground", False),
        ("background", True),
        ("window_move", True),
    ],
)
def test_perform_action_clear_map_hover_dispatches_to_real_backends(
    schemacraft_mod, monkeypatch, win_input_type, background_click
):
    input_mod = importlib.import_module("module.automation.input_handlers.input")
    handle = _DummyHandle(active=True, rect=(100, 50, 1380, 770))
    moved_positions = []

    monkeypatch.setattr(schemacraft_mod.cfg, "simulator", False)
    monkeypatch.setattr(schemacraft_mod.cfg, "win_input_type", win_input_type)
    monkeypatch.setattr(schemacraft_mod.cfg, "background_click", background_click)
    monkeypatch.setattr(schemacraft_mod.screen, "handle", handle)
    monkeypatch.setattr(input_mod.screen, "handle", handle)
    monkeypatch.setattr(input_mod.win32api, "GetCursorPos", lambda: (500, 400))
    monkeypatch.setattr(input_mod.win32api, "SetCursorPos", lambda pos: moved_positions.append(pos))
    monkeypatch.setattr(input_mod.pyautogui, "moveTo", lambda x, y: moved_positions.append((x, y)))
    monkeypatch.setattr(schemacraft_mod.auto, "input_handler", schemacraft_mod.auto.input_handler)

    schemacraft_mod.auto.init_input()
    monkeypatch.setattr(schemacraft_mod.auto.input_handler, "is_pause", False)

    worker = schemacraft_mod.SchemacraftRun()
    worker.perform_action(schemacraft_mod.CLEAR_MAP_HOVER, 1280, 720, steam=True)

    assert moved_positions == [(1060, 85)]


def test_window_move_mouse_to_blank_skips_when_inactive_outside_or_already_at_target(schemacraft_mod, monkeypatch):
    input_mod = importlib.import_module("module.automation.input_handlers.input")
    handle = _DummyHandle(active=False, rect=(100, 50, 1380, 770))
    moved_positions = []
    cursor_pos = [(500, 400)]

    monkeypatch.setattr(schemacraft_mod.cfg, "simulator", False)
    monkeypatch.setattr(schemacraft_mod.cfg, "win_input_type", "window_move")
    monkeypatch.setattr(schemacraft_mod.cfg, "background_click", True)
    monkeypatch.setattr(schemacraft_mod.screen, "handle", handle)
    monkeypatch.setattr(input_mod.screen, "handle", handle)
    monkeypatch.setattr(input_mod.win32api, "GetCursorPos", lambda: cursor_pos[0])
    monkeypatch.setattr(input_mod.win32api, "SetCursorPos", lambda pos: moved_positions.append(pos))
    monkeypatch.setattr(input_mod.pyautogui, "moveTo", lambda x, y: moved_positions.append((x, y)))
    monkeypatch.setattr(schemacraft_mod.auto, "input_handler", schemacraft_mod.auto.input_handler)

    schemacraft_mod.auto.init_input()
    monkeypatch.setattr(schemacraft_mod.auto.input_handler, "is_pause", False)

    schemacraft_mod.auto.mouse_to_blank((1060, 85))
    assert moved_positions == []

    handle._active = True
    cursor_pos[0] = (20, 20)
    schemacraft_mod.auto.mouse_to_blank((1060, 85))
    assert moved_positions == []

    cursor_pos[0] = (1060, 85)
    schemacraft_mod.auto.mouse_to_blank((1060, 85))
    assert moved_positions == []

    cursor_pos[0] = (500, 400)
    schemacraft_mod.auto.mouse_to_blank((1060, 85))
    assert moved_positions == [(1060, 85)]
