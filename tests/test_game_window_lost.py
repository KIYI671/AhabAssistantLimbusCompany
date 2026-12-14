"""
截图时找不到游戏窗口：截图层只报告错误，由业务线程重启一次游戏，监控线程不重复重启。
"""

LOST_WINDOW_BACKEND = r"""
import json
from types import SimpleNamespace

import module.automation.automation as automation_module
import module.automation.screenshot as screenshot_module
from module.automation import auto
from module.automation.input_handlers import AbstractInput
from module.my_error.my_error import withOutGameWinError


class LostWindowBackend:
    capabilities = SimpleNamespace(display_name="测试后端")

    def __init__(self):
        self.calls = []

    def capture_screenshot(self, gray):
        self.calls.append("capture")
        raise withOutGameWinError("未找到游戏窗口句柄，无法截图")

    def stop_game(self):
        self.calls.append("stop_game")
        return True

    def connect(self):
        self.calls.append("connect")

    def create_input_handler(self):
        self.calls.append("create_input_handler")
        return AbstractInput()

    def start_game(self):
        self.calls.append("start_game")

    def prepare_window(self):
        self.calls.append("prepare_window")


backend = LostWindowBackend()
automation_module.get_active_backend = lambda: backend
screenshot_module.get_active_backend = lambda: backend

monitor_frame = auto.take_monitor_screenshot()
monitor_calls = list(backend.calls)
backend.calls.clear()
business_frame = auto.take_screenshot(interval=0)
print(json.dumps({
    "monitor": {"frame": monitor_frame, "calls": monitor_calls},
    "business": {"frame": business_frame, "calls": backend.calls},
}))
"""

WIN32_BACKGROUND_CAPTURE_WITHOUT_WINDOW = r"""
import json
import os
from types import SimpleNamespace

from module.automation import auto
from module.automation.screenshot import ScreenShot
from module.game_and_screen import screen
from module.my_error.my_error import withOutGameWinError

side_effects = []
os.system = lambda command: side_effects.append(command) or 0
auto.init_game = lambda: side_effects.append("init_game")
screen.handle = SimpleNamespace(hwnd=0, isMinimized=False)

try:
    ScreenShot.background_screenshot()
    outcome = "returned"
except withOutGameWinError:
    outcome = "raised"
print(json.dumps({"outcome": outcome, "side_effects": side_effects}))
"""


def test_business_screenshot_restarts_the_game_once_and_monitor_screenshot_leaves_it_alone(run_scenario):
    assert run_scenario(LOST_WINDOW_BACKEND) == {
        "monitor": {"frame": None, "calls": ["capture"]},
        "business": {
            "frame": None,
            "calls": ["capture", "stop_game", "connect", "create_input_handler", "start_game", "prepare_window"],
        },
    }


def test_win32_background_capture_without_a_window_reports_it_instead_of_restarting_the_game(run_scenario):
    assert run_scenario(WIN32_BACKGROUND_CAPTURE_WITHOUT_WINDOW) == {"outcome": "raised", "side_effects": []}
