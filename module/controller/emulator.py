"""
模拟器后端：MuMu、BlueStacks 5 与通用 ADB。

包装 `module/automation/input_handlers/simulator/` 里现有的连接类。这些连接类把唯一连接
存在类属性 `connection_device` 上，后端只负责按设置建立连接，并把操作转发给该连接。
"""

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any, Final

from module.logger import log
from module.my_error.my_error import userStopError

from .backend import BackendCapabilities, GameBackend
from .registry import ANY_EMULATOR, BackendSpec

if TYPE_CHECKING:
    from PIL.Image import Image

SIMULATOR_TYPE_MUMU: Final = 0
SIMULATOR_TYPE_BLUESTACKS: Final = 1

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

BLUESTACKS_CAPABILITIES = BackendCapabilities(
    backend_id="bluestacks",
    display_name="BlueStacks 5 模拟器",
    platforms=frozenset({"windows"}),
    is_emulator=True,
    swipe_profile="minitouch",
    supports_emulator_lifecycle=True,
    supports_instance_name=True,
)

ADB_CAPABILITIES = BackendCapabilities(
    backend_id="adb",
    display_name="通用 ADB 模拟器",
    platforms=frozenset({"windows", "macos", "linux"}),
    is_emulator=True,
    swipe_profile="minitouch",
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


class _EmulatorBackend(GameBackend, ABC):
    """
    模拟器后端的公共部分：所有操作转发给当前的设备连接。
    """

    def __init__(self, cfg: Any) -> None:
        self._cfg = cfg

    @abstractmethod
    def _device(self) -> Any:
        """
        返回当前设备连接，尚未连接时返回 None。
        """

    def is_connected(self) -> bool:
        return self._device() is not None

    def create_input_handler(self) -> Any:
        log.debug(f"使用{self.capabilities.display_name}输入模块")
        return self._device()

    def start_game(self) -> None:
        self._device().start_game()

    def stop_game(self) -> bool:
        # 不用 is_game_running() 做门槛：它只看前台应用，游戏在后台时也要关掉
        device = self._device()
        if device is None:
            log.warning("模拟器连接当前不可用，跳过关闭游戏；后续初始化将重建连接")
            return False
        return bool(device.close_current_app())

    def is_game_running(self) -> bool:
        device = self._device()
        if device is None:
            return False
        try:
            return bool(device.check_game_alive())
        except Exception as e:
            log.debug(f"检查模拟器内游戏状态失败: {e}")
            return False

    def close_emulator(self) -> bool:
        device = self._device()
        if device is None or not self.capabilities.supports_emulator_lifecycle:
            return False
        device.close_simulator()
        return True

    @abstractmethod
    def _capture(self, gray: bool) -> "Image":
        """
        通过当前连接截一帧画面，失败时抛出异常。
        """

    def capture_screenshot(self, gray: bool = True) -> "Image | None":
        try:
            return self._capture(gray)
        except userStopError:
            raise
        except Exception as e:
            log.debug(f"{self.capabilities.display_name}截图报错 {type(e).__name__}: {e}")
            return None


class MumuBackend(_EmulatorBackend):
    """
    通过 MuMu 12 的 nemu IPC 截图和触控，并用 MuMuManager 管理模拟器。
    """

    capabilities = MUMU_CAPABILITIES

    def _device(self) -> Any:
        from module.automation.input_handlers.simulator.mumu_control import MumuControl

        return MumuControl.connection_device

    def connect(self) -> None:
        from module.automation.input_handlers.simulator.mumu_control import MumuControl

        port = int(self._cfg.simulator_port)
        number = int(self._cfg.mumu_instance_number)
        instance = resolve_mumu_instance(port, number)
        log.debug(
            f"init_game: 模拟器类型=Mumu, 实例编号={instance}, simulator_port={port}, mumu_instance_number={number}"
        )
        MumuControl.clean_connect()
        MumuControl(instance_number=instance)

    def cleanup(self) -> None:
        from module.automation.input_handlers.simulator.mumu_control import MumuControl

        MumuControl.clean_connect()

    def _capture(self, gray: bool) -> "Image":
        from PIL import Image

        device = self._device()
        if device is None:
            log.error("未连接到MuMu模拟器")
            raise ConnectionError("未连接到MuMu模拟器")
        image = Image.fromarray(device.screenshot())
        return image.convert("L") if gray else image


class AdbBackend(_EmulatorBackend):
    """
    通过 ADB + minitouch 操作任意安卓模拟器或设备。

    只依赖 `simulator_host` / `simulator_port` 设置与 adbutils，不读注册表，可以直接复用到
    macOS / Linux 上的 Android Studio 模拟器（AVD）和 MuMu。
    """

    capabilities = ADB_CAPABILITIES

    def _device(self) -> Any:
        from module.automation.input_handlers.simulator.simulator_control import SimulatorControl

        return SimulatorControl.connection_device

    def connect(self) -> None:
        from module.automation.input_handlers.simulator.simulator_control import SimulatorControl

        # 启动时先清理旧连接
        SimulatorControl.clean_connect()
        SimulatorControl()

    def cleanup(self) -> None:
        from module.automation.input_handlers.simulator.simulator_control import SimulatorControl

        SimulatorControl.clean_connect()

    def _capture(self, gray: bool) -> "Image":
        from PIL import Image

        from module.automation.input_handlers.simulator.simulator_control import SimulatorControl

        if SimulatorControl.connection_device is None:
            log.warning("ADB 连接对象已丢失，正在等待或重新初始化模拟器连接")
        image = Image.fromarray(SimulatorControl.get_connection().screenshot())
        return image.convert("L") if gray else image


class BlueStacksBackend(AdbBackend):
    """
    BlueStacks 5：沿用 ADB 连接，另外按实例名启动和关闭本机模拟器。
    """

    capabilities = BLUESTACKS_CAPABILITIES


MUMU_SPEC = BackendSpec(capabilities=MUMU_CAPABILITIES, factory=MumuBackend, simulator_type=SIMULATOR_TYPE_MUMU)
BLUESTACKS_SPEC = BackendSpec(
    capabilities=BLUESTACKS_CAPABILITIES, factory=BlueStacksBackend, simulator_type=SIMULATOR_TYPE_BLUESTACKS
)
ADB_SPEC = BackendSpec(capabilities=ADB_CAPABILITIES, factory=AdbBackend, simulator_type=ANY_EMULATOR)
