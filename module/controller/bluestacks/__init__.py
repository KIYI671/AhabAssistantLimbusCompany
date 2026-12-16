"""
BlueStacks 5 后端：沿用 ADB 后端的截图和触控。连接前后的实例启动、等待开机、重启和关闭在
`device.py`，找实例和启停进程在 `launcher.py`。
"""

from typing import TYPE_CHECKING

from ..adb import AdbBackend
from ..backend import BackendCapabilities
from ..registry import BackendSpec
from .launcher import BLUESTACKS_SIMULATOR_TYPE

if TYPE_CHECKING:
    from .device import BlueStacksDevice

BLUESTACKS_CAPABILITIES = BackendCapabilities(
    backend_id="bluestacks",
    display_name="BlueStacks 5 模拟器",
    platforms=frozenset({"windows"}),
    is_emulator=True,
    swipe_profile="minitouch",
    supports_emulator_lifecycle=True,
    supports_instance_name=True,
)


class BlueStacksBackend(AdbBackend):
    capabilities = BLUESTACKS_CAPABILITIES

    def _new_device(self) -> "BlueStacksDevice":
        from .device import BlueStacksDevice

        return BlueStacksDevice()


BLUESTACKS_SPEC = BackendSpec(
    capabilities=BLUESTACKS_CAPABILITIES, factory=BlueStacksBackend, simulator_type=BLUESTACKS_SIMULATOR_TYPE
)
