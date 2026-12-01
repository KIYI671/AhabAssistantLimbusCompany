import sys
from unittest.mock import Mock

import pytest

if sys.platform != "linux":
    pytest.skip("Linux X11 capture", allow_module_level=True)

from Xlib import X

from module.game_and_screen import x11_shm
from module.game_and_screen.x11_handle import X11Handle


def test_window_read_falls_back_after_shm_attach_denied(monkeypatch):
    create = Mock(side_effect=OSError("shm attach denied"))
    monkeypatch.setattr(x11_shm, "ShmBuffer", create)
    handle = X11Handle()
    handle._disp = Mock()
    win = Mock()
    win.get_image.return_value.data = b"pixels"
    for _ in range(2):
        assert handle._window_pixels(win, 4, 3) == b"pixels"
    create.assert_called_once()
    win.get_image.assert_called_with(0, 0, 4, 3, X.ZPixmap, 0xFFFFFFFF)


def test_window_read_reuses_and_grows_shm(monkeypatch):
    small = Mock(capacity=48)
    large = Mock(capacity=96)
    create = Mock(side_effect=[small, large])
    monkeypatch.setattr(x11_shm, "ShmBuffer", create)
    handle = X11Handle()
    handle._disp = Mock()
    win = Mock()
    assert handle._window_pixels(win, 4, 3) == small.read.return_value
    assert handle._window_pixels(win, 2, 3) == small.read.return_value
    assert handle._window_pixels(win, 8, 3) == large.read.return_value
    small.close.assert_called_once()
    assert create.call_count == 2
    win.get_image.assert_not_called()


@pytest.mark.parametrize("use_shm", [True, False])
def test_capture_and_input_share_client_origin(monkeypatch, use_shm):
    # A server-side top border moves the whole window. A Wine title bar is
    # inside the drawable and must also be removed from the captured pixels.
    handle = X11Handle()
    win = Mock()
    win.get_geometry.return_value = Mock(width=2, height=15, depth=24)
    handle._hwnd = 1
    handle._content_offset_cache[(2, 15)] = 13
    monkeypatch.setattr(handle, "_window_obj", lambda *args: win)
    monkeypatch.setattr(handle, "_root_position", lambda window: (40, 13))
    pixels = bytes(2 * 13 * 4) + bytes([0, 0, 255, 0]) * 4
    handle._shm_unavailable = not use_shm
    if use_shm:
        handle._shm_buffer = Mock(capacity=len(pixels))
        handle._shm_buffer.read.return_value = pixels
    else:
        win.get_image.return_value.data = pixels

    image = handle.capture_window_image()
    assert image.size == (2, 2)
    assert image.tobytes() == bytes([255, 0, 0]) * 4
    assert handle.rect(client=True) == (40, 26, 42, 28)
