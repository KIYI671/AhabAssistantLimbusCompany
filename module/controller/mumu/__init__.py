"""
MuMu 12 后端：通过 nemu IPC 截图和触控，用 MuMuManager 启停模拟器，用 ADB 管理游戏应用。

只支持 Windows 版 MuMu 12。MuMuManager 命令行在 `manager.py`，nemu IPC 在 `nemu_ipc.py`，
设备在 `device.py`，截图在 `capture.py`，输入在 `input.py`；连接时才导入这些模块。
"""

from typing import Any, Final

from module.logger import log

from ..android import AndroidBackend
from ..backend import BackendCapabilities
from ..registry import BackendSpec

SIMULATOR_TYPE_MUMU: Final = 0

# MuMu 12 第 0 号实例的 ADB 端口，之后每个实例端口加 32
MUMU_BASE_ADB_PORT: Final = 16384
MUMU_ADB_PORT_STEP: Final = 32

MUMU_CAPABILITIES = BackendCapabilities(
    backend_id="mumu",
    display_name="MuMu 模拟器",
    platforms=frozenset({"windows"}),
    is_emulator=True,
    swipe_profile="nemu",
    supports_emulator_lifecycle=True,
)


def resolve_mumu_instance(simulator_port: int, mumu_instance_number: int) -> int:
    """
    按设置的 ADB 端口 `simulator_port` 或实例编号 `mumu_instance_number` 推算 MuMu 实例编号。

    端口优先：端口为 MuMu 默认端口序列（16384 + 32n）时取 n，其他端口回退到 0 号实例；
    端口为 0 时使用实例编号，实例编号为 -1 表示未设置，同样回退到 0 号实例。
    """
    if simulator_port != 0:
        offset = simulator_port - MUMU_BASE_ADB_PORT
        if offset >= 0 and offset % MUMU_ADB_PORT_STEP == 0:
            return offset // MUMU_ADB_PORT_STEP
        log.info("设置的模拟器端口非常用默认端口，使用默认mumu模拟器")
        return 0
    if mumu_instance_number == -1:
        log.info("未设置模拟器端口或实例编号，使用默认mumu模拟器")
        return 0
    return mumu_instance_number


class MumuBackend(AndroidBackend):
    capabilities = MUMU_CAPABILITIES

    def connect(self) -> None:
        from .device import MumuDevice
        from .input import MumuInput

        port = int(self._cfg.simulator_port)
        number = int(self._cfg.mumu_instance_number)
        instance = resolve_mumu_instance(port, number)
        log.debug(
            f"init_game: 模拟器类型=Mumu, 实例编号={instance}, simulator_port={port}, mumu_instance_number={number}"
        )
        self.cleanup()
        device = MumuDevice(instance)
        # 连接失败也保留设备：之后的截图和输入会再次尝试连接 nemu IPC，下次 cleanup 断开已建立的连接
        self._device = device
        self._input = MumuInput(device.ipc)
        device.open()

    def _capture(self) -> Any:
        device = self._open_device()
        if device is None:
            log.error("未连接到MuMu模拟器")
            raise ConnectionError("未连接到MuMu模拟器")
        return device.screenshot()


MUMU_SPEC = BackendSpec(capabilities=MUMU_CAPABILITIES, factory=MumuBackend, simulator_type=SIMULATOR_TYPE_MUMU)
