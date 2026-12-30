"""坐标期望值来自 Android 11 AVD 上通过 auto 发送手势时用 getevent 录到的原始值（#1104）。"""

from module.automation.input_handlers.simulator.touch_geometry import TouchGeometry

AVD_ROTATION_90 = TouchGeometry(1080, 1920, 1, 32767, 32767)
AVD_ROTATION_270 = TouchGeometry(1080, 1920, 3, 32767, 32767)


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
