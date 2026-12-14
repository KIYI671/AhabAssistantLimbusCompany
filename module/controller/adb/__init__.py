"""
通用 ADB 后端：通过 ADB 截图（screencap）、minitouch 触控，操作任意安卓模拟器或设备。

只依赖 `simulator_host` / `simulator_port` 设置与 adbutils，不读注册表，可以直接用在
macOS / Linux 上的 Android Studio 模拟器（AVD）和 MuMu。连接在 `device.py`，截图在
`capture.py`，输入在 `input.py`。
"""

from typing import TYPE_CHECKING, Any

from module.logger import log

from ..android import AndroidBackend
from ..backend import BackendCapabilities
from ..registry import ANY_EMULATOR, BackendSpec

if TYPE_CHECKING:
    from .device import AdbDevice

ADB_CAPABILITIES = BackendCapabilities(
    backend_id="adb",
    display_name="通用 ADB 模拟器",
    platforms=frozenset({"windows", "macos", "linux"}),
    is_emulator=True,
    swipe_profile="minitouch",
)


class AdbBackend(AndroidBackend):
    capabilities = ADB_CAPABILITIES

    def _new_device(self) -> "AdbDevice":
        from .device import AdbDevice

        return AdbDevice()

    def _connect_new_device(self) -> "AdbDevice":
        from .input import AdbInput

        self.cleanup()
        device = self._new_device()
        # 连接失败也保留设备：之后的截图和输入会再次尝试连接
        self._device = device
        self._input = AdbInput(device)
        device.open()
        return device

    def connect(self) -> None:
        self._connect_new_device()

    def _capture(self) -> Any:
        device = self._device
        if device is None or not device.is_open:
            log.warning("ADB 连接对象已丢失，正在等待或重新初始化模拟器连接")
        if device is None:
            device = self._connect_new_device()
        return device.screenshot()


ADB_SPEC = BackendSpec(capabilities=ADB_CAPABILITIES, factory=AdbBackend, simulator_type=ANY_EMULATOR)
