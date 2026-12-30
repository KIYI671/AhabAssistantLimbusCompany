"""
Win32 后端设置游戏窗口时，屏幕放不下设定的分辨率要让任务停下来，而不是继续反复调整窗口。
"""

import pytest

SCENARIO = r"""
import json
from types import SimpleNamespace

from module.config import cfg
from module.controller.win32.screen import screen
from module.my_error.my_error import resolutionSettingError

cfg.set_value("background_click", False)
cfg.set_value("win_input_type", "foreground")
screen.handle = SimpleNamespace(
    monitor_size=lambda work_area=True: ({work_area}),
    width=lambda client=False: 1280,
    height=lambda client=False: 720,
)
try:
    screen.check_win_size({win_size})
    outcome = "continued"
except resolutionSettingError:
    outcome = "stopped"
print(json.dumps(outcome))
"""


@pytest.mark.parametrize(
    ("work_area", "win_size", "expected"),
    [
        ((1920, 1040), 1080, "stopped"),
        ((2560, 1400), 1080, "continued"),
    ],
    ids=["1080p-on-1080p-screen-with-taskbar", "1080p-on-1440p-screen"],
)
def test_window_setup_stops_the_task_only_when_the_screen_cannot_fit_the_configured_size(
    run_scenario, work_area, win_size, expected
):
    code = SCENARIO.replace("{work_area}", repr(work_area)).replace("{win_size}", str(win_size))

    assert run_scenario(code) == expected
