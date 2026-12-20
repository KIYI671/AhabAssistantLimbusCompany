from types import SimpleNamespace

import pytest

from module.automation.input_handlers.simulator.app_state import (
    get_foreground_package,
    parse_foreground_package,
)
from module.automation.input_handlers.simulator.mumu_control import MumuControl
from module.automation.input_handlers.simulator.simulator_control import (
    SimulatorControl,
)

GAME_PACKAGE = "com.ProjectMoon.LimbusCompany"


class FakeDevice:
    def __init__(self, activity_output, app_current_package="com.android.launcher"):
        self.activity_output = activity_output
        self.current_package = app_current_package
        self.shell_calls = []
        self.app_current_calls = 0

    def shell(self, cmdargs, **kwargs):
        self.shell_calls.append((cmdargs, kwargs))
        if cmdargs == ["dumpsys", "activity", "activities"]:
            return self.activity_output
        return ""

    def app_current(self):
        self.app_current_calls += 1
        return SimpleNamespace(package=self.current_package)


@pytest.mark.parametrize(
    "output",
    [
        "mResumedActivity: ActivityRecord{1abc u0 com.example/.MainActivity t1}",
        "ResumedActivity: ActivityRecord{1abc u0 com.example/.MainActivity t1}",
        "topResumedActivity=ActivityRecord{1abc u0 com.example/.MainActivity t1}",
        "mCurrentFocus=Window{1abc u0 com.example/com.example.MainActivity}",
        ("mFocusedApp=AppWindowToken{1abc token=Token{2def ActivityRecord{3ghi u0 com.example/.MainActivity t1}}}"),
    ],
)
def test_parse_foreground_package_supports_activity_dump_markers(output):
    assert parse_foreground_package(output) == "com.example"


def test_parse_foreground_package_prefers_resumed_activity_over_focus():
    output = """
        topResumedActivity=ActivityRecord{1abc u0 com.ProjectMoon.LimbusCompany/.LimbusCompanyActivity t1}
        mCurrentFocus=Window{2def u0 com.android.systemui/com.android.systemui.statusbar.phone.PhoneStatusBarView}
    """

    assert parse_foreground_package(output) == GAME_PACKAGE


def test_get_foreground_package_uses_fast_activity_dump_only():
    device = FakeDevice(
        "topResumedActivity=ActivityRecord{1abc u0 com.ProjectMoon.LimbusCompany/.LimbusCompanyActivity t1}"
    )

    assert get_foreground_package(device) == GAME_PACKAGE
    assert device.shell_calls == [(["dumpsys", "activity", "activities"], {})]
    assert device.app_current_calls == 0


def test_get_foreground_package_falls_back_when_activity_dump_has_no_marker():
    device = FakeDevice("mCurrentFocus=null", app_current_package=GAME_PACKAGE)

    assert get_foreground_package(device) == GAME_PACKAGE
    assert device.app_current_calls == 1


def test_mumu_get_current_package_avoids_app_current_on_mumu_output():
    device = FakeDevice(
        "mCurrentFocus=Window{1abc u0 com.ProjectMoon.LimbusCompany/"
        "com.ProjectMoon.LimbusCompany.LimbusCompanyActivity}"
    )
    control = object.__new__(MumuControl)
    control.device = device

    assert control.get_current_package() == GAME_PACKAGE
    assert device.app_current_calls == 0


def test_simulator_check_game_alive_uses_fast_activity_dump():
    device = FakeDevice(
        "topResumedActivity=ActivityRecord{1abc u0 com.ProjectMoon.LimbusCompany/.LimbusCompanyActivity t1}"
    )
    control = object.__new__(SimulatorControl)
    control.simulator_device = device
    control.game_package_name = GAME_PACKAGE

    assert control.check_game_alive() is True
    assert device.app_current_calls == 0


def test_simulator_start_skips_monkey_when_top_resumed_activity_is_game():
    device = FakeDevice(
        "topResumedActivity=ActivityRecord{1abc u0 com.ProjectMoon.LimbusCompany/.LimbusCompanyActivity t1}"
    )
    control = object.__new__(SimulatorControl)
    control.simulator_device = device
    control.game_package_name = GAME_PACKAGE

    control._start_game_via_adb()

    assert len(device.shell_calls) == 1
