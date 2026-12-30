import inspect
import threading
import time
from concurrent.futures import Future
from concurrent.futures import TimeoutError as FutureTimeoutError
from unittest.mock import MagicMock

import pytest

from module.automation.input_handlers.simulator.mumu_control import MumuControl


def test_mumu_screenshot_default_timeout_is_1_5s():
    sig = inspect.signature(MumuControl.screenshot)
    assert sig.parameters["timeout"].default == 1.5


def test_mumu_screenshot_keeps_pending_future_on_timeout():
    ctrl = MumuControl.__new__(MumuControl)
    ctrl.connect_id = 1
    ctrl.height = 1080
    ctrl.width = 1920
    ctrl._screenshot_state_lock = threading.Lock()
    ctrl._screenshot_pending_since = time.monotonic()

    pending = MagicMock(spec=Future)
    pending.result.side_effect = FutureTimeoutError()
    ctrl._pending_screenshot = pending

    with pytest.raises(TimeoutError, match=r"MuMu截图超过 0\.02s"):
        ctrl.screenshot(timeout=0.02)

    assert ctrl._pending_screenshot is pending
    pending.result.assert_called_once_with(timeout=0.02)
