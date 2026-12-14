"""
安卓后端的公共部分：游戏跑在安卓系统里（模拟器或真机），所有操作转发给当前的设备连接。
"""

from abc import ABC, abstractmethod
from typing import TYPE_CHECKING, Any

from module.logger import log
from module.my_error.my_error import userStopError

from .backend import GameBackend

if TYPE_CHECKING:
    from PIL.Image import Image


class AndroidBackend(GameBackend, ABC):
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
