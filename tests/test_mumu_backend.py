"""
MuMu 12 后端：拉起实例、nemu IPC 连接、截图、触控与按键、游戏启停和重连。

只替换外部边界：注册表、MuMuManager 命令行、以普通用户身份运行的命令、nemu IPC 动态库、
adb server 和时钟。MuMu 的安装目录在临时目录里真实建出来。
"""

from collections.abc import Callable
from typing import Any

import pytest

GAME = "com.ProjectMoon.LimbusCompany"
DLL_12 = "load_dll MuMuPlayer/nx_device/12.0/shell/sdk/external_renderer_ipc.dll"
DLL_15 = "load_dll MuMuPlayer/nx_device/15.0/shell/sdk/external_renderer_ipc.dll"

HARNESS = r"""
import ctypes
import json
import subprocess
import time
import winreg
from pathlib import Path
from types import SimpleNamespace

clock = [1000.0]


def fake_sleep(seconds):
    clock[0] += max(float(seconds), 0.0)


time.sleep = fake_sleep
time.time = lambda: clock[0]

import adbutils
import numpy as np

import utils.utils

GAME = "com.ProjectMoon.LimbusCompany"
CWD = Path.cwd().resolve()
ROOT = CWD / "MuMuPlayer"
for relative in (
    "shell/MuMuManager.exe",
    "nx_device/12.0/shell/sdk/external_renderer_ipc.dll",
    "nx_device/15.0/shell/sdk/external_renderer_ipc.dll",
):
    (ROOT / relative).parent.mkdir(parents=True, exist_ok=True)
    (ROOT / relative).write_bytes(b"")

events = []


def rel(path):
    return Path(path).resolve().relative_to(CWD).as_posix()


class World:
    keptlive = "false"
    states = []
    android_version = "12.0"
    connect_ids = []
    disconnect_errors = []
    adb_connect_replies = []
    foreground = "com.android.launcher"
    size = (64, 36)
    frame = None


world = World()


def take(queue, default):
    return queue.pop(0) if queue else default


def open_key(root, path):
    if path.endswith("\\MuMuPlayer-12.0"):
        return object()
    raise FileNotFoundError(path)


def query_value(key, name):
    values = {"DisplayIcon": f'"{ROOT / "shell" / "MuMuPlayer.exe"}"', "DisplayVersion": "4.1.21.3254"}
    return values[name], 1


winreg.OpenKey = open_key
winreg.QueryValueEx = query_value
winreg.CloseKey = lambda key: None


def manager_args(command):
    tokens = command.replace('"', " ").split() if isinstance(command, str) else [str(t) for t in command]
    for index, token in enumerate(tokens):
        if token.endswith("MuMuManager.exe"):
            return " ".join(tokens[index + 1 :])
    return None


def manager_reply(args):
    if args == "setting -v 0 -k app_keptlive":
        return json.dumps({"app_keptlive": world.keptlive})
    if args == "info -v 0":
        return json.dumps({"player_state": take(world.states, "start_finished"), "android_version": world.android_version})
    if args == "adb -v 0":
        return json.dumps({"adb_host": "127.0.0.1", "adb_port": 16384})
    return ""


real_run = subprocess.run


def fake_run(command, *args, **kwargs):
    args_text = manager_args(command)
    if args_text is None:
        return real_run(command, *args, **kwargs)
    events.append(f"manager {args_text}")
    return SimpleNamespace(stdout=manager_reply(args_text), stderr="", returncode=0)


subprocess.run = fake_run
utils.utils.run_as_user = lambda command, timeout=30: events.append(f"run_as_user {manager_args(command)}")


class FakeAdbDevice:
    def shell(self, command, timeout=None):
        text = command if isinstance(command, str) else " ".join(command)
        if text == "dumpsys activity activities":
            return f"mResumedActivity: ActivityRecord{{abc u0 {world.foreground}/.MainActivity t1}}"
        return ""

    def app_current(self):
        return SimpleNamespace(package=world.foreground)

    def app_stop(self, package):
        events.append(f"app_stop {package}")

    def app_start(self, package):
        events.append(f"app_start {package}")


def fake_connect(serial, timeout=None):
    events.append(f"adb.connect {serial}")
    return take(world.adb_connect_replies, f"connected to {serial}")


def fake_disconnect(serial, raise_error=False):
    events.append(f"adb.disconnect {serial}")
    return f"disconnected {serial}"


adbutils.adb.connect = fake_connect
adbutils.adb.disconnect = fake_disconnect
adbutils.adb.device = lambda serial=None, **kwargs: FakeAdbDevice()


class FakeNemuLib:
    def __init__(self):
        def nemu_connect(folder, instance):
            connect_id = take(world.connect_ids, 5)
            events.append(f"nemu_connect {rel(folder)} {instance} -> {connect_id}")
            return connect_id

        def nemu_disconnect(connect_id):
            events.append(f"nemu_disconnect {connect_id}")
            error = take(world.disconnect_errors, None)
            if error is not None:
                raise error
            return 0

        def nemu_capture_display(connect_id, display_id, length, width_ptr, height_ptr, pixels):
            width, height = world.size
            if length == 0:
                events.append("nemu_capture_display size")
                width_ptr.contents.value = width
                height_ptr.contents.value = height
                return 0
            events.append("nemu_capture_display frame")
            rgba = np.dstack([world.frame, np.full((height, width), 255, np.uint8)])
            data = np.ascontiguousarray(np.flipud(rgba)).tobytes()
            ctypes.memmove(pixels.contents, data, len(data))
            return 0

        def nemu_input_event_touch_down(connect_id, display_id, x, y):
            events.append(f"touch_down@{connect_id} {x} {y}")
            return 0

        def nemu_input_event_touch_up(connect_id, display_id):
            events.append(f"touch_up@{connect_id}")
            return 0

        def nemu_input_event_key_down(connect_id, display_id, key_code):
            events.append(f"key_down@{connect_id} {key_code}")
            return 0

        def nemu_input_event_key_up(connect_id, display_id, key_code):
            events.append(f"key_up@{connect_id} {key_code}")
            return 0

        def nemu_input_text(connect_id, length, buffer):
            events.append(f"input_text@{connect_id} {buffer.value.decode()}")
            return 0

        for function in (
            nemu_connect,
            nemu_disconnect,
            nemu_capture_display,
            nemu_input_event_touch_down,
            nemu_input_event_touch_up,
            nemu_input_event_key_down,
            nemu_input_event_key_up,
            nemu_input_text,
        ):
            setattr(self, function.__name__, function)


from module.config import cfg
from module.controller.mumu import MumuBackend

real_cdll = ctypes.CDLL


def fake_cdll(path, *args, **kwargs):
    if str(path).endswith("external_renderer_ipc.dll"):
        events.append(f"load_dll {rel(path)}")
        return FakeNemuLib()
    return real_cdll(path, *args, **kwargs)


ctypes.CDLL = fake_cdll

cfg["simulator_type"] = 0
cfg["simulator_port"] = 0
cfg["mumu_instance_number"] = 0
cfg["start_emulator_timeout"] = 10
cfg["set_win_size"] = 1080

backend = MumuBackend(cfg)


def only(*prefixes):
    return [event for event in events if event.startswith(prefixes)]


def report(**values):
    print(json.dumps(values))
"""


@pytest.fixture
def scenario(run_scenario: Callable[[str], Any], monkeypatch: pytest.MonkeyPatch) -> Callable[[str], Any]:
    # nemu IPC 报错时会把标准输出换成按系统区域编码的流（AALC-40），中文日志在非中文区域下写不出去
    monkeypatch.setenv("PYTHONUTF8", "1")
    return lambda code: run_scenario(HARNESS + code)


def test_launches_the_instance_and_connects_over_nemu_ipc(scenario: Callable[[str], Any]) -> None:
    outcome = scenario(
        """
world.states = ["stopped", "start_finished"]
backend.connect()
report(connected=backend.is_connected(), events=events)
"""
    )

    assert outcome == {
        "connected": True,
        "events": [
            "manager setting -v 0 -k app_keptlive",
            "run_as_user control -v 0 launch",
            "manager info -v 0",
            "manager info -v 0",
            "manager adb -v 0",
            "manager info -v 0",
            DLL_12,
            "nemu_connect MuMuPlayer 0 -> 5",
            "manager adb -v 0",
            "adb.connect 127.0.0.1:16384",
        ],
    }


def test_turns_off_keep_alive_before_launching_a_running_instance(scenario: Callable[[str], Any]) -> None:
    outcome = scenario(
        """
world.keptlive = "true"
backend.connect()
report(manager=only("manager setting", "manager control", "run_as_user"))
"""
    )

    assert outcome["manager"] == [
        "manager setting -v 0 -k app_keptlive",
        "manager control -v 0 shutdown",
        "manager setting -v 0 -k app_keptlive -val false",
        "run_as_user control -v 0 launch",
    ]


def test_screenshot_is_upright_rgb_and_adapts_the_window_size(scenario: Callable[[str], Any]) -> None:
    outcome = scenario(
        """
world.size = (1280, 720)
world.frame = np.random.default_rng(0).integers(0, 256, size=(720, 1280, 3), dtype=np.uint8)
backend.connect()
events.clear()
image = backend.capture_screenshot(gray=False)
report(
    same_pixels=bool((np.asarray(image) == world.frame).all()),
    gray_mode=backend.capture_screenshot().mode,
    set_win_size=cfg.set_win_size,
    events=events,
)
"""
    )

    assert outcome == {
        "same_pixels": True,
        "gray_mode": "L",
        "set_win_size": 720,
        "events": ["nemu_capture_display size", "nemu_capture_display frame", "nemu_capture_display frame"],
    }


def test_touch_keys_and_text_use_native_input(scenario: Callable[[str], Any]) -> None:
    outcome = scenario(
        """
backend.connect()
events.clear()
handler = backend.create_input_handler()
handler.mouse_click(100, 200)
handler.key_press("esc")
handler.input_text("abc")
taps = list(events)
events.clear()
handler.mouse_drag(100, 200, dx=300)
end_x, end_y = (int(v) for v in events[-2].split()[1:])
report(taps=taps, drag=[events[0], events[-1]], end_offset=max(abs(end_x - 400), abs(end_y - 200)))
"""
    )

    assert outcome == {
        "taps": [
            "nemu_capture_display size",
            "touch_down@5 100 200",
            "touch_up@5",
            "key_down@5 1",
            "key_up@5 1",
            "input_text@5 abc",
        ],
        "drag": ["touch_down@5 100 200", "touch_up@5"],
        "end_offset": outcome["end_offset"],
    }
    # 拖动路径会丢掉离上一个点不足 min_distance（10 像素）的点，最后一个触点可能停在终点附近
    assert outcome["end_offset"] < 10


def test_game_control_goes_through_adb_and_the_emulator_through_mumu_manager(
    scenario: Callable[[str], Any],
) -> None:
    outcome = scenario(
        """
backend.connect()
events.clear()
running_in_background = backend.is_game_running()
stopped = backend.stop_game()
world.foreground = GAME
running_in_front = backend.is_game_running()
backend.start_game()
closed = backend.close_emulator()
report(
    running_in_background=running_in_background,
    running_in_front=running_in_front,
    stopped=stopped,
    closed=closed,
    events=only("app_", "run_as_user"),
)
"""
    )

    assert outcome == {
        "running_in_background": False,
        "running_in_front": True,
        "stopped": True,
        "closed": True,
        "events": [f"app_stop {GAME}", f"app_start {GAME}", "run_as_user control -v 0 shutdown"],
    }


def test_reconnects_even_when_the_old_nemu_connection_cannot_be_closed(scenario: Callable[[str], Any]) -> None:
    outcome = scenario(
        """
world.connect_ids = [5, 9]
world.disconnect_errors = [RuntimeError("Emulator instance is probably dead")]
backend.connect()
backend.connect()
backend.create_input_handler().mouse_click(100, 200)
report(events=only("nemu_connect", "nemu_disconnect", "adb.disconnect", "touch_down"))
"""
    )

    assert outcome["events"] == [
        "nemu_connect MuMuPlayer 0 -> 5",
        "nemu_disconnect 5",
        "adb.disconnect 127.0.0.1:16384",
        "nemu_connect MuMuPlayer 0 -> 9",
        "touch_down@9 100 200",
    ]


def test_switches_to_the_other_ipc_library_after_three_failed_connections(scenario: Callable[[str], Any]) -> None:
    outcome = scenario(
        """
world.connect_ids = [0] * 6 + [7]
backend.connect()
report(connected=backend.is_connected(), loads=only("load_dll"), launches=len(only("run_as_user")))
"""
    )

    assert outcome == {"connected": True, "loads": [DLL_12, DLL_12, DLL_12, DLL_15], "launches": 4}


def test_restarts_the_emulator_when_adb_refuses_three_times(scenario: Callable[[str], Any]) -> None:
    outcome = scenario(
        """
world.adb_connect_replies = ["failed to connect to 127.0.0.1:16384"] * 3
backend.connect()
report(connected=backend.is_connected(), events=only("run_as_user", "adb.connect"))
"""
    )

    assert outcome == {
        "connected": True,
        "events": [
            "run_as_user control -v 0 launch",
            "adb.connect 127.0.0.1:16384",
            "adb.connect 127.0.0.1:16384",
            "adb.connect 127.0.0.1:16384",
            "run_as_user control -v 0 shutdown",
            "run_as_user control -v 0 launch",
            "adb.connect 127.0.0.1:16384",
        ],
    }
