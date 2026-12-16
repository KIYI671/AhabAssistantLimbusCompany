from concurrent.futures import ThreadPoolExecutor
from itertools import pairwise
from pathlib import Path
from threading import Event
from unittest.mock import Mock

import pytest

from module.automation.gestures import AdbGestures, Gestures, WindowsGestures, scroll_swipe
from module.automation.input_backend import InputBackend
from module.automation.input_handlers.simulator.bluestacks_control import BLUESTACKS_SIMULATOR_TYPE
from module.automation.input_handlers.simulator.simulator_control import SimulatorControl
from module.automation.interactions import Interactions
from module.config import cfg
from module.controller.adb.input import AdbInput
from module.controller.adb.pyminitouch import MNTDevice
from module.controller.input import Device, Key, Stroke


@pytest.mark.parametrize("distance", [40, 60])
def test_short_team_scroll_moves_strictly_towards_the_end(distance: int) -> None:
    swipe = scroll_swipe((120, 900), (0, distance), 0.3, brake=WindowsGestures.scroll_brake)
    positions = [swipe.start[1], *(segment.to[1] for segment in swipe.segments)]

    assert (positions[0], positions[-1]) == (900, 900 + distance)
    assert all(before < after for before, after in pairwise(positions))


DATA = Path(__file__).parent / "unit/module/controller/adb/data"


class RecordedTouch(MNTDevice):
    def __init__(self, path: str, max_x: int, max_y: int) -> None:
        self.server = Mock()
        self.server.touch_screen.path = path
        self.connection = Mock(max_x=max_x, max_y=max_y)


class ReconnectingSimulator(SimulatorControl):
    def __init__(self) -> None:
        self.simulator_device = Mock()
        self.simulator_device.shell.return_value = (
            DATA / "bluestacks5_android13_landscape_dumpsys_input.txt"
        ).read_text(encoding="utf-8")
        self.simulator_control = RecordedTouch("/dev/input/event4", 1919, 1079)
        self.simulator_size = (1920, 1080)

    def reconnect(self, reason: str) -> bool:
        self.simulator_device = Mock()
        self.simulator_device.shell.return_value = (DATA / "avd_api30_landscape_dumpsys_input.txt").read_text(
            encoding="utf-8"
        )
        self.simulator_control = RecordedTouch("/dev/input/event2", 720, 1280)
        self.simulator_size = (720, 1280)
        return True


def test_bluestacks_skill_chain_starts_at_the_same_pixel_as_drag() -> None:
    connection = ReconnectingSimulator()
    actions = OfflineInteractions(AdbInput(connection), AdbGestures())
    start = (100, 150)
    actions.mouse_drag(*start, dx=200)
    actions.mouse_drag_link([start, (300, 150), (500, 200)])

    # 蓝叠横屏的自然方向就是横向，连线曾把同一起点旋转到了 (1770, 100)。
    commands = connection.simulator_control.connection.send.call_args_list
    downs = [line for call in commands for line in call.args[0].splitlines() if line.startswith("d ")]
    assert downs == ["d 0 100 150 100", "d 0 100 150 100"]


def test_bluestacks_scrolls_the_team_list_with_native_swipe(monkeypatch: pytest.MonkeyPatch) -> None:
    connection = ReconnectingSimulator()
    connection.is_bluestacks = True
    monkeypatch.setattr(cfg, "simulator", True, raising=False)
    monkeypatch.setattr(cfg, "simulator_type", BLUESTACKS_SIMULATOR_TYPE, raising=False)
    monkeypatch.setattr(cfg, "set_win_size", 1080, raising=False)
    monkeypatch.setattr(SimulatorControl, "connection_device", connection)

    Interactions().mouse_swipe_for_scroll(188, 540, dy=495, precise=True)

    # 4a827f51：蓝叠上用 minitouch 滚动编队列表会误触发队伍的拖拽排序。
    connection.simulator_device.shell.assert_called_with(["input", "swipe", "188", "540", "188", "1035", "300"])
    connection.simulator_control.connection.send.assert_not_called()


def test_retried_scroll_uses_the_new_emulator_and_its_touch_coordinates() -> None:
    connection = ReconnectingSimulator()
    connection.simulator_control.connection.send.side_effect = TimeoutError("device offline")
    actions = OfflineInteractions(AdbInput(connection), AdbGestures())
    actions.mouse_swipe_for_scroll(100, 200, dy=100, precise=True)

    send = connection.simulator_control.connection.send
    send.assert_called_once()
    commands = send.call_args.args[0].splitlines()
    # 新实例横屏且旋转了 90°，沿用旧实例的方向、分辨率或触控范围都会点错。
    assert commands[0] == "d 0 520 100 100"
    assert [line for line in commands if line.startswith("m ")][-1] == "m 0 420 100 100"


class OfflineInteractions(Interactions):
    def __init__(self, device: Device | None = None, gestures: Gestures | None = None) -> None:
        self.device = device
        self.gestures = gestures or Gestures()
        super().__init__()

    def init_input(self) -> None:
        self._backend = InputBackend(self.device or Mock(spec_set=Device), self.gestures)


def test_reselecting_the_input_device_preserves_manual_pause() -> None:
    actions = OfflineInteractions()
    original = actions.input_handler
    actions.set_pause()
    assert actions.check_pause()

    actions.init_input()

    assert actions.input_handler is not original
    assert actions.check_pause()


def test_retry_monitor_can_click_while_the_battle_shortcut_waits() -> None:
    actions = OfflineInteractions()
    started = Event()

    def confirm_battle() -> None:
        started.set()
        actions.key_press("enter")

    actions.suspend_interactions()
    with ThreadPoolExecutor(max_workers=2) as pool:
        task = pool.submit(confirm_battle)
        try:
            assert started.wait(timeout=1)
            retry = pool.submit(actions.monitor_mouse_click, 20, 40)
            assert retry.result(timeout=1)
            actions.input_handler.perform.assert_called_once_with(Stroke((20, 40)))
            actions.input_handler.press.assert_not_called()
        finally:
            actions.resume_interactions()
        task.result(timeout=1)
    actions.input_handler.press.assert_called_once_with(Key.ENTER)
