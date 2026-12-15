"""模拟器触控设备选择与坐标换算（#1105、#1104）。

数据来自 Android 11 AVD（API 30 google_apis x86_64，自然方向 1080x1920，横屏 1920x1080），
它有 11 个坐标范围 32767 的 virtio 触屏，只有一个绑定主屏。期望的触控坐标是同一台 AVD 上
经 auto 发出手势时用 getevent 录到的原始值。Android 17 AVD（API 37）的触屏布局和坐标结果相同，
只有 dumpsys input 的格式不同。蓝叠 5（Android 9、13）和 MuMu（Android 15）的数据同样是横屏时的实测输出。
"""

from pathlib import Path

import pytest

from module.automation.input_handlers.simulator.touch_geometry import (
    TouchDeviceError,
    TouchGeometry,
    select_display_touchscreen,
)

DATA = Path(__file__).parent / "data"
AVD_LANDSCAPE = (DATA / "avd_api30_landscape_dumpsys_input.txt").read_text(encoding="utf-8")
AVD_ROTATION_90 = TouchGeometry(1080, 1920, 1, 32767, 32767)
AVD_ROTATION_270 = TouchGeometry(1080, 1920, 3, 32767, 32767)


def test_avd_uses_the_touchscreen_bound_to_the_main_display():
    screen = select_display_touchscreen(AVD_LANDSCAPE)

    assert (screen.name, screen.path, screen.orientation) == ("virtio_input_multi_touch_1", "/dev/input/event2", 1)


def test_android_17_avd_uses_the_touchscreen_bound_to_the_main_display():
    # Android 12 起段标题带设备数、DeviceType 写作 TOUCH_SCREEN、每个设备后多一行 EventHub Devices；
    # 这份是 Android 17（API 37 google_apis x86_64）AVD 横屏时的实测输出，minitouch 自动选到的是 event12
    android17 = (DATA / "avd_api37_landscape_dumpsys_input.txt").read_text(encoding="utf-8")

    screen = select_display_touchscreen(android17)

    assert (screen.name, screen.path, screen.orientation) == ("virtio_input_multi_touch_1", "/dev/input/event2", 1)


@pytest.mark.parametrize(
    ("capture", "expected"),
    [
        # Android 9：Viewport 行不带类型名，Configuration 段另有缩进更深的 Viewport 行
        ("bluestacks5_android9_landscape_dumpsys_input.txt", ("BlueStacks Virtual Touch", "/dev/input/event4", 0)),
        ("bluestacks5_android13_landscape_dumpsys_input.txt", ("BlueStacks Virtual Touch", "/dev/input/event4", 0)),
        # MuMu 自然方向是竖屏，横屏时方向为 1
        ("mumu_android15_landscape_dumpsys_input.txt", ("Xiaomi Touchscreen", "/dev/input/event4", 1)),
    ],
)
def test_emulator_uses_its_main_display_touchscreen(capture, expected):
    screen = select_display_touchscreen((DATA / capture).read_text(encoding="utf-8"))

    assert (screen.name, screen.path, screen.orientation) == expected


def test_no_touchscreen_bound_to_the_main_display_is_reported_instead_of_guessing():
    unbound = AVD_LANDSCAPE.replace("displayId=0,", "displayId=-1,")

    with pytest.raises(TouchDeviceError, match="virtio_input_multi_touch_8"):
        select_display_touchscreen(unbound)


def test_landscape_avd_scroll_maps_to_rotated_full_touch_range():
    assert AVD_ROTATION_90.to_touch(950, 840) == (7281, 16213)
    assert AVD_ROTATION_90.to_touch(950, 465) == (18659, 16213)


def test_right_side_vertical_scroll_stays_vertical_on_landscape_avd():
    start, end = (1700, 840), (1700, 465)

    assert AVD_ROTATION_90.clamp(*end) == end
    assert AVD_ROTATION_90.to_touch(*start)[1] == AVD_ROTATION_90.to_touch(*end)[1] == 29013


def test_rotation_270_drag_is_not_mirrored():
    assert AVD_ROTATION_270.to_touch(940, 840) == (25486, 16724)


def test_portrait_avd_is_scaled_without_rotation():
    portrait = TouchGeometry(1080, 1920, 0, 32767, 32767)

    assert portrait.to_touch(540, 1500) == (16384, 25600)
    assert portrait.to_touch(540, 1000) == (16384, 17067)


def test_luxcavation_drag_up_past_the_top_edge_keeps_going_off_screen():
    # mouse_drag_down(940, 500, reverse=-2) ends at y = -100; main 和 MuMu 后端都不裁剪，设备照收
    assert AVD_ROTATION_90.to_touch(940, 500) == (17597, 16043)
    assert AVD_ROTATION_90.to_touch(940, -100) == (35801, 16043)
    assert AVD_ROTATION_270.to_touch(940, -100) == (-3034, 16724)


def test_shop_drag_down_past_the_bottom_edge_keeps_going_off_screen():
    # mouse_drag(940, 700, dy=500) ends at y = 1200
    assert AVD_ROTATION_90.to_touch(940, 700) == (11528, 16043)
    assert AVD_ROTATION_90.to_touch(940, 1200) == (-3642, 16043)
