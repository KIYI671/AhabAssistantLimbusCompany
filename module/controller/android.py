"""
安卓后端的公共部分：游戏跑在安卓系统里（模拟器或真机）。

每次 `connect()` 新建一个设备连接和配套的输入对象，由后端实例持有；
启停游戏、截图和关闭模拟器都转发给这个连接。
"""

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any, Final, Protocol

from module.logger import log
from module.my_error.my_error import userStopError

from .backend import GameBackend

if TYPE_CHECKING:
    from PIL.Image import Image

    from .input import AbstractInput

GAME_PACKAGE: Final = "com.ProjectMoon.LimbusCompany"


class AndroidDevice(Protocol):
    @property
    def is_open(self) -> bool: ...

    def close(self) -> None: ...

    def start_game(self) -> None: ...

    def stop_game(self) -> bool: ...

    def is_game_running(self) -> bool: ...

    def screenshot(self) -> Any: ...

    def close_emulator(self) -> None: ...


class AndroidBackend(GameBackend, ABC):
    def __init__(self, cfg: Any) -> None:
        self._cfg = cfg
        self._device: AndroidDevice | None = None
        self._input: "AbstractInput | None" = None

    def _open_device(self) -> AndroidDevice | None:
        device = self._device
        return device if device is not None and device.is_open else None

    def is_connected(self) -> bool:
        return self._open_device() is not None

    def create_input_handler(self) -> "AbstractInput | None":
        log.debug(f"使用{self.capabilities.display_name}输入模块")
        return self._input if self.is_connected() else None

    def cleanup(self) -> None:
        if self._device is not None:
            self._device.close()
        self._device = None
        self._input = None

    def start_game(self) -> None:
        if self._device is None:
            raise ConnectionError(f"尚未连接{self.capabilities.display_name}")
        self._device.start_game()

    def stop_game(self) -> bool:
        # 不用 is_game_running() 做门槛：它只看前台应用，游戏在后台时也要关掉
        device = self._open_device()
        if device is None:
            log.warning("模拟器连接当前不可用，跳过关闭游戏；后续初始化将重建连接")
            return False
        return bool(device.stop_game())

    def is_game_running(self) -> bool:
        device = self._open_device()
        if device is None:
            return False
        try:
            return bool(device.is_game_running())
        except Exception as e:
            log.debug(f"检查模拟器内游戏状态失败: {e}")
            return False

    def close_emulator(self) -> bool:
        device = self._open_device()
        if device is None or not self.capabilities.supports_emulator_lifecycle:
            return False
        device.close_emulator()
        return True

    @abstractmethod
    def _capture(self) -> Any:
        """
        通过当前连接截一帧 RGB 画面（numpy 数组），失败时抛出异常。
        """

    def capture_screenshot(self, gray: bool = True) -> "Image | None":
        from PIL import Image

        try:
            image = Image.fromarray(self._capture())
        except userStopError:
            raise
        except Exception as e:
            log.debug(f"{self.capabilities.display_name}截图报错 {type(e).__name__}: {e}")
            return None
        return image.convert("L") if gray else image
