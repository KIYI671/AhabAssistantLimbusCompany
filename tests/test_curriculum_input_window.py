"""输入防悬停抖动、禁止鼠标 API 静态守卫与窗口对齐测试。"""

from __future__ import annotations

import inspect
from pathlib import Path
from types import SimpleNamespace

from tasks.event.curriculum import input_ctrl, window
from tasks.event.curriculum.input_ctrl import InputController, _axis_shift


def test_no_forbidden_mouse_move_apis_in_curriculum_package():
    """硬红线：整个 curriculum 包绝不调用移动用户光标的 API。"""
    forbidden = (
        "SetCursorPos",
        "pyautogui",
        "moveTo",
        "mouse_move",
        "set_mouse_pos",
        "mouse_to_blank",
        "mouse_click_blank",
    )
    pkg_dir = Path(inspect.getfile(input_ctrl)).parent
    for py_file in pkg_dir.glob("*.py"):
        src = py_file.read_text(encoding="utf-8")
        for api in forbidden:
            assert api not in src, f"{py_file.name} 不允许包含禁用鼠标 API: {api}"


def test_axis_shift_stays_inside_work_area():
    # 右侧空间充足时向右挪 80px
    assert _axis_shift(1, win_origin=100, win_extent=800, work_lo=0, work_hi=1920) == 80
    # 贴近右边界时朝左挪
    assert _axis_shift(1, win_origin=1110, win_extent=800, work_lo=0, work_hi=1920) == -80
    # 两侧余量都小于最小阈值时不抖动
    assert _axis_shift(1, win_origin=10, win_extent=1900, work_lo=0, work_hi=1920) == 0


def test_click_only_jitters_in_window_move_mode(monkeypatch):
    jitter_calls = []
    clicks = []

    class _FakeAuto:
        screenshot = SimpleNamespace(size=(1920, 1080))

        def mouse_action_with_pos(self, pos, offset=True, action="click", times=1):
            clicks.append((pos, offset))

    ctrl = InputController(auto=_FakeAuto())
    monkeypatch.setattr(ctrl, "_jitter_hover", lambda x, y: jitter_calls.append((x, y)) or True)

    monkeypatch.setattr(InputController, "_is_window_move_mode", staticmethod(lambda: False))
    ctrl.click((500, 500), "后台模式点击")
    assert jitter_calls == []

    monkeypatch.setattr(InputController, "_is_window_move_mode", staticmethod(lambda: True))
    ctrl.click((500, 500), "后台增强点击", offset=False)
    assert jitter_calls == [(500, 500)]
    assert clicks[-1] == ((500, 500), False)


def test_window_aligner_fullscreen_and_restore_logic():
    class _FakeHandle:
        def __init__(self, cw, ch, sw, sh):
            self._c = (cw, ch)
            self._s = (sw, sh)

        def width(self, client=False):
            return self._c[0]

        def height(self, client=False):
            return self._c[1]

        def monitor_size(self):
            return self._s

    # 客户区已等于目标尺寸（1920x1080）时不算全屏
    scr_same = SimpleNamespace(handle=_FakeHandle(1920, 1080, 1920, 1080))
    assert window.WindowAligner._is_fullscreen(scr_same, (1920, 1080)) is False

    # 客户区铺满屏幕且目标更小（1280x720）时判为全屏
    assert window.WindowAligner._is_fullscreen(scr_same, (1280, 720)) is True
