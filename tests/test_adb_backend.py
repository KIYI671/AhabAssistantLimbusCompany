"""
通用 ADB 与 BlueStacks 5 后端：连接、截图、输入、断线重连、游戏启停和蓝叠实例的启动关闭。

只替换外部边界：adb server（adbutils）、设备上的 minitouch、蓝叠启动器和时钟。
"""

from collections.abc import Callable
from typing import Any

import pytest

GAME = "com.ProjectMoon.LimbusCompany"

HARNESS = r"""
import json
import time
from types import SimpleNamespace

clock = [1000.0]


def fake_sleep(seconds):
    clock[0] += max(float(seconds), 0.0)


time.sleep = fake_sleep
time.time = lambda: clock[0]

import adbutils
import cv2
import numpy as np
from adbutils.errors import AdbError

from module.config import cfg
from module.controller.adb import AdbBackend
from module.controller.adb.pyminitouch.actions import MNTDevice
from module.controller.bluestacks import BlueStacksBackend
from module.controller.bluestacks.launcher import BlueStacksInstance, BlueStacksLauncher

GAME = "com.ProjectMoon.LimbusCompany"
events = []
frame = np.random.default_rng(0).integers(0, 256, size=(36, 64, 3), dtype=np.uint8)
png = cv2.imencode(".png", cv2.cvtColor(frame, cv2.COLOR_RGB2BGR))[1].tobytes()


class World:
    connect_replies = []
    device_errors = []
    shell_errors = {}
    boot_completed = []
    foreground = "com.android.launcher"
    activities = ""
    wm_size = "Physical size: 1080x1920"
    mnt_max_x = 1080


world = World()


def take(queue, default):
    return queue.pop(0) if queue else default


class FakeAdbDevice:
    def __init__(self, serial):
        self.serial = serial

    def shell(self, cmd, timeout=None, stream=False, encoding="utf-8"):
        text = cmd if isinstance(cmd, str) else " ".join(cmd)
        events.append(f"shell {text}")
        for prefix, errors in world.shell_errors.items():
            if text.startswith(prefix) and errors:
                raise errors.pop(0)
        if text == "screencap -p":
            return png
        if text == "wm size":
            return world.wm_size
        if text == "getprop sys.boot_completed":
            return take(world.boot_completed, "1")
        if text == "dumpsys activity activities":
            return world.activities
        return ""

    def app_stop(self, package):
        events.append(f"app_stop {package}")

    def app_current(self):
        return SimpleNamespace(package=world.foreground)

    def list_packages(self):
        return [GAME]


def fake_connect(serial, timeout=None):
    events.append(f"adb.connect {serial}")
    reply = take(world.connect_replies, f"connected to {serial}")
    if isinstance(reply, Exception):
        raise reply
    return reply


def fake_disconnect(serial, raise_error=False):
    events.append(f"adb.disconnect {serial}")
    return f"disconnected {serial}"


def fake_device(serial=None, **kwargs):
    error = take(world.device_errors, None)
    if error is not None:
        events.append(f"adb.device {serial} failed")
        raise error
    return FakeAdbDevice(serial)


adbutils.adb.connect = fake_connect
adbutils.adb.disconnect = fake_disconnect
adbutils.adb.device = fake_device


def mnt_init(self, device_id):
    events.append(f"minitouch start {device_id}")
    self.connection = SimpleNamespace(max_x=world.mnt_max_x)
    self.real_width = 0
    self.real_height = 0


MNTDevice.__init__ = mnt_init
MNTDevice.stop = lambda self: events.append("minitouch stop")
MNTDevice.up = lambda self, contact_id=0: events.append("minitouch up")
MNTDevice.ext_smooth_swipe = lambda self, points, pressure=100, duration=None, part=None, no_down=None, no_up=None: (
    events.append(f"minitouch drag {points} duration={duration} part={part} no_up={no_up}")
)
MNTDevice.swipe = lambda self, points, pressure=100, duration=None, no_down=None, no_up=None: (
    events.append(f"minitouch path {points} duration={duration}")
)
MNTDevice._send_swipe_plan_in_one_batch = lambda self, plan, pressure=100: events.append(
    f"minitouch swipe from {plan[0][0]} to {plan[-1][0]}"
)

bluestacks_instance = BlueStacksInstance(name="Pie64", display_name="BlueStacks App Player", adb_port=5565)


class FakeLauncher:
    def resolve_instance(self, requested_name="", requested_port=0):
        events.append(f"resolve instance name={requested_name!r} port={requested_port}")
        return bluestacks_instance

    def launch(self, instance, stale_process_timeout=20.0):
        events.append(f"launch {instance.name}")
        return True

    def close(self, instance, timeout=15.0):
        events.append(f"close {instance.name}")


BlueStacksLauncher.discover = classmethod(lambda cls: FakeLauncher())

cfg["simulator_type"] = 10
cfg["simulator_host"] = "127.0.0.1"
cfg["simulator_port"] = 5555
cfg["bluestacks_instance_name"] = ""
cfg["start_emulator_timeout"] = 30
cfg["adb_reconnect_on_error"] = True
cfg["set_win_size"] = 1080


def same_pixels(image):
    return image is not None and bool((np.asarray(image) == frame).all())


def report(**values):
    print(json.dumps(values, ensure_ascii=False))
"""


@pytest.fixture
def scenario(run_scenario: Callable[[str], Any]) -> Callable[[str], Any]:
    return lambda code: run_scenario(HARNESS + code)


def test_connects_to_the_configured_endpoint_and_captures_the_screen(scenario: Callable[[str], Any]) -> None:
    outcome = scenario(
        """
backend = AdbBackend(cfg)
backend.connect()
color = backend.capture_screenshot(gray=False)
gray = backend.capture_screenshot()
report(connected=backend.is_connected(), same_pixels=same_pixels(color), gray_mode=gray.mode, events=events)
"""
    )

    assert outcome == {
        "connected": True,
        "same_pixels": True,
        "gray_mode": "L",
        "events": [
            "adb.connect 127.0.0.1:5555",
            "minitouch start 127.0.0.1:5555",
            "shell wm size",
            "shell screencap -p",
            "shell screencap -p",
        ],
    }


def test_taps_keys_and_text_go_through_adb_shell_in_screen_coordinates(scenario: Callable[[str], Any]) -> None:
    outcome = scenario(
        """
backend = AdbBackend(cfg)
backend.connect()
events.clear()
handler = backend.create_input_handler()
handler.mouse_click(100, 200)
handler.key_press("esc")
handler.input_text("hello world")
report(events=events)
"""
    )

    assert outcome["events"] == [
        "shell input tap 100 200",
        "shell input keyevent 111",
        "shell input text hello%sworld",
    ]


def test_drags_on_a_portrait_device_are_rotated_into_touch_coordinates(scenario: Callable[[str], Any]) -> None:
    outcome = scenario(
        """
backend = AdbBackend(cfg)
backend.connect()
events.clear()
handler = backend.create_input_handler()
handler.mouse_drag(100, 200, drag_time=0.2, dy=300)
handler.mouse_drag_link([(100, 200), (300, 200)], drag_time=0.15)
handler.mouse_swipe_for_scroll(500, 400, dy=-200)
report(events=events)
"""
    )

    assert outcome["events"] == [
        "minitouch drag [(880, 100), (580, 100)] duration=20.0 part=50 no_up=True",
        "minitouch up",
        "minitouch path [(880, 100), (880, 300)] duration=150.0",
        "minitouch swipe from (680, 500) to (880, 500)",
    ]


def test_scrolls_on_a_landscape_device_use_android_input_swipe(scenario: Callable[[str], Any]) -> None:
    outcome = scenario(
        """
world.wm_size = "Physical size: 1920x1080"
world.mnt_max_x = 1920
backend = AdbBackend(cfg)
backend.connect()
events.clear()
handler = backend.create_input_handler()
handler.mouse_drag(100, 200, drag_time=0.2, dy=300)
handler.mouse_swipe_for_scroll(500, 400, duration=0.3, dy=-200)
handler.mouse_swipe_for_scroll(500, 1000, duration=0.3, dy=500)
report(events=events)
"""
    )

    assert outcome["events"] == [
        "minitouch drag [(100, 200), (100, 500)] duration=20.0 part=50 no_up=True",
        "minitouch up",
        "shell input swipe 500 400 500 200 300",
        "shell input swipe 500 1000 500 1079 300",
    ]


def test_a_lost_connection_is_rebuilt_once_and_the_action_retried(scenario: Callable[[str], Any]) -> None:
    outcome = scenario(
        """
backend = AdbBackend(cfg)
backend.connect()
events.clear()
world.shell_errors["screencap"] = [AdbError("device offline")]
image = backend.capture_screenshot(gray=False)
report(same_pixels=same_pixels(image), events=events)
"""
    )

    assert outcome == {
        "same_pixels": True,
        "events": [
            "shell screencap -p",
            "minitouch stop",
            "adb.disconnect 127.0.0.1:5555",
            "adb.connect 127.0.0.1:5555",
            "minitouch start 127.0.0.1:5555",
            "shell wm size",
            "shell screencap -p",
        ],
    }


def test_with_reconnect_turned_off_a_failed_screenshot_returns_nothing(scenario: Callable[[str], Any]) -> None:
    outcome = scenario(
        """
cfg["adb_reconnect_on_error"] = False
backend = AdbBackend(cfg)
backend.connect()
events.clear()
world.shell_errors["screencap"] = [AdbError("device offline")]
image = backend.capture_screenshot(gray=False)
report(image_is_none=image is None, events=events)
"""
    )

    assert outcome == {"image_is_none": True, "events": ["shell screencap -p"]}


def test_connect_gives_up_after_three_refused_attempts(scenario: Callable[[str], Any]) -> None:
    outcome = scenario(
        """
world.connect_replies = ["failed to connect to 127.0.0.1:5555"] * 3
backend = AdbBackend(cfg)
try:
    backend.connect()
    error = None
except RuntimeError as e:
    error = str(e)
report(error=error, connected=backend.is_connected(), events=events)
"""
    )

    assert outcome["error"].startswith("无法连接到模拟器设备")
    assert outcome["connected"] is False
    assert outcome["events"] == ["adb.connect 127.0.0.1:5555"] * 3


def test_game_control_targets_the_limbus_package(scenario: Callable[[str], Any]) -> None:
    outcome = scenario(
        """
backend = AdbBackend(cfg)
backend.connect()
events.clear()
running_in_background = backend.is_game_running()
stopped = backend.stop_game()
world.foreground = GAME
running_in_front = backend.is_game_running()
backend.start_game()
world.activities = f"  mResumedActivity: ActivityRecord{{1 u0 {GAME}/com.unity3d.player.UnityPlayerActivity t5}}"
backend.start_game()
report(
    running_in_background=running_in_background,
    running_in_front=running_in_front,
    stopped=stopped,
    closed_emulator=backend.close_emulator(),
    events=events,
)
"""
    )

    assert outcome == {
        "running_in_background": False,
        "running_in_front": True,
        "stopped": True,
        "closed_emulator": False,
        "events": [
            "shell dumpsys activity activities",
            f"app_stop {GAME}",
            "shell dumpsys activity activities",
            "shell dumpsys activity activities",
            f"shell monkey -p {GAME} -c android.intent.category.LAUNCHER 1",
            "shell dumpsys activity activities",
        ],
    }


def test_bluestacks_starts_the_local_instance_when_adb_does_not_answer(scenario: Callable[[str], Any]) -> None:
    outcome = scenario(
        """
cfg["simulator_type"] = 1
world.connect_replies = ["cannot connect to 127.0.0.1:5565"]
world.boot_completed = ["0", "1"]
backend = BlueStacksBackend(cfg)
backend.connect()
report(connected=backend.is_connected(), events=events)
"""
    )

    assert outcome == {
        "connected": True,
        "events": [
            "resolve instance name='' port=5555",
            "adb.connect 127.0.0.1:5565",
            "launch Pie64",
            "adb.connect 127.0.0.1:5565",
            "shell getprop sys.boot_completed",
            "shell getprop sys.boot_completed",
            "shell dumpsys activity activities",
            f"shell monkey -p {GAME} -c android.intent.category.LAUNCHER 1",
            "minitouch start 127.0.0.1:5565",
            "shell wm size",
        ],
    }


def test_bluestacks_restarts_an_instance_whose_adb_stops_answering(scenario: Callable[[str], Any]) -> None:
    outcome = scenario(
        """
cfg["simulator_type"] = 1
world.device_errors = [AdbError("device offline")] * 3
world.connect_replies = ["connected to 127.0.0.1:5565"] * 3 + ["cannot connect"]
backend = BlueStacksBackend(cfg)
backend.connect()
lifecycle = [e for e in events if e.split()[0] in ("launch", "close", "adb.device", "minitouch")]
report(connected=backend.is_connected(), lifecycle=lifecycle)
"""
    )

    assert outcome == {
        "connected": True,
        "lifecycle": [
            "adb.device 127.0.0.1:5565 failed",
            "adb.device 127.0.0.1:5565 failed",
            "adb.device 127.0.0.1:5565 failed",
            "close Pie64",
            "launch Pie64",
            "minitouch start 127.0.0.1:5565",
        ],
    }


def test_bluestacks_close_emulator_shuts_down_the_instance(scenario: Callable[[str], Any]) -> None:
    outcome = scenario(
        """
cfg["simulator_type"] = 1
backend = BlueStacksBackend(cfg)
backend.connect()
events.clear()
closed = backend.close_emulator()
report(closed=closed, connected=backend.is_connected(), events=events)
"""
    )

    assert outcome == {
        "closed": True,
        "connected": False,
        "events": ["minitouch stop", "adb.disconnect 127.0.0.1:5565", "close Pie64"],
    }


def test_remote_bluestacks_is_only_reached_over_adb(scenario: Callable[[str], Any]) -> None:
    outcome = scenario(
        """
cfg["simulator_type"] = 1
cfg["simulator_host"] = "192.168.1.20"
backend = BlueStacksBackend(cfg)
backend.connect()
try:
    backend.close_emulator()
    close_error = None
except RuntimeError as e:
    close_error = str(e)
report(connected=backend.is_connected(), close_error=close_error, events=events)
"""
    )

    assert outcome == {
        "connected": True,
        "close_error": "远程蓝叠仅支持 ADB 连接，不能关闭远程主机上的模拟器",
        "events": [
            "adb.connect 192.168.1.20:5555",
            "shell getprop sys.boot_completed",
            "shell dumpsys activity activities",
            f"shell monkey -p {GAME} -c android.intent.category.LAUNCHER 1",
            "minitouch start 192.168.1.20:5555",
            "shell wm size",
        ],
    }
