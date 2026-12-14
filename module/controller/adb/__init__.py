"""
通用 ADB 后端：通过 ADB 截图（screencap）、minitouch 触控，操作任意安卓模拟器或设备。

只依赖 `simulator_host` / `simulator_port` 设置与 adbutils，不读注册表，可以直接用在
macOS / Linux 上的 Android Studio 模拟器（AVD）和 MuMu。连接类在 `device.py`。
"""

from typing import TYPE_CHECKING, Any

from module.logger import log

from ..android import AndroidBackend
from ..backend import BackendCapabilities
from ..registry import ANY_EMULATOR, BackendSpec

if TYPE_CHECKING:
    from PIL.Image import Image

ADB_CAPABILITIES = BackendCapabilities(
    backend_id="adb",
    display_name="通用 ADB 模拟器",
    platforms=frozenset({"windows", "macos", "linux"}),
    is_emulator=True,
    swipe_profile="minitouch",
)


class AdbBackend(AndroidBackend):
    capabilities = ADB_CAPABILITIES

    def _device(self) -> Any:
        from .device import SimulatorControl

        return SimulatorControl.connection_device

    def connect(self) -> None:
        from .device import SimulatorControl

        # 启动时先清理旧连接
        SimulatorControl.clean_connect()
        SimulatorControl()

    def cleanup(self) -> None:
        from .device import SimulatorControl

        SimulatorControl.clean_connect()

    def _capture(self, gray: bool) -> "Image":
        from PIL import Image

        from .device import SimulatorControl

        if SimulatorControl.connection_device is None:
            log.warning("ADB 连接对象已丢失，正在等待或重新初始化模拟器连接")
        image = Image.fromarray(SimulatorControl.get_connection().screenshot())
        return image.convert("L") if gray else image


ADB_SPEC = BackendSpec(capabilities=ADB_CAPABILITIES, factory=AdbBackend, simulator_type=ANY_EMULATOR)
