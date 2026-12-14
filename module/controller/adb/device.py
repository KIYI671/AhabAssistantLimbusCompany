"""
到一台安卓设备的 ADB 连接：连接与断开、minitouch 触控通道、屏幕尺寸、游戏应用的启停，
以及操作中途断线时重建一次连接再重试。

BlueStacks 在 `bluestacks/device.py` 里继承 `AdbDevice`，在连接前后插入实例的启动、等待开机和重启。
"""

import re
import threading
from dataclasses import dataclass
from time import sleep
from typing import TYPE_CHECKING, Callable, TypeVar

import adbutils
from adbutils import adb
from adbutils.errors import AdbError

from module.config import cfg
from module.logger import log
from utils.adb_endpoint import build_adb_endpoint

from ..android import GAME_PACKAGE
from ..foreground import get_foreground_package, parse_foreground_package
from .capture import screencap
from .pyminitouch import MNTDevice

if TYPE_CHECKING:
    import numpy as np

T = TypeVar("T")
ADB_CONNECT_TIMEOUT = 10.0
ADB_GAME_STATE_TIMEOUT = 5.0
ADB_GAME_START_TIMEOUT = 15.0
ADB_INITIALIZATION_ERROR_LIMIT = 3

_RECOVERABLE_ERROR_MARKERS = (
    "device",
    "not found",
    "offline",
    "closed",
    "WinError 10054",
    "sendall",
    "意外截图",
    "截图解码失败",
    "minitouch",
    "Broken pipe",
    "timed out",
    "timeout",
    "超时",
)


class AdbUnresponsiveError(RuntimeError):
    """设备还在运行，但它的 ADB 不再回应命令。"""


@dataclass(frozen=True)
class AdbSession:
    """
    一次成功的连接：ADB 设备句柄、minitouch 触控通道和屏幕尺寸。
    """

    adb: adbutils.AdbDevice
    touch: MNTDevice
    width: int
    height: int
    # 触控坐标系是横屏（如 BlueStacks）时不用旋转坐标，滚动改用 `input swipe`
    native_landscape: bool


def adb_connect_succeeded(message: str) -> bool:
    normalized = message.strip().lower()
    return normalized.startswith(("connected to ", "already connected to "))


def is_recoverable_connection_error(error: Exception) -> bool:
    message = str(error).casefold()
    return isinstance(error, (AdbError, TimeoutError, AdbUnresponsiveError)) or any(
        marker.casefold() in message for marker in _RECOVERABLE_ERROR_MARKERS
    )


def try_adb_connect(endpoint: str, timeout: float) -> str:
    """
    请求 adb server 连接 `endpoint`，返回 adb 的回复；出错时返回错误信息。
    """
    try:
        return str(adb.connect(endpoint, timeout=timeout))
    except Exception as exc:
        return str(exc)


def launch_game(device: adbutils.AdbDevice) -> None:
    """
    游戏不在前台时，用 monkey 启动它。
    """
    activities = str(device.shell(["dumpsys", "activity", "activities"], timeout=ADB_GAME_STATE_TIMEOUT))
    if parse_foreground_package(activities) == GAME_PACKAGE:
        log.debug("游戏已在模拟器前台运行，跳过重复启动")
        return
    device.shell(
        ["monkey", "-p", GAME_PACKAGE, "-c", "android.intent.category.LAUNCHER", "1"],
        timeout=ADB_GAME_START_TIMEOUT,
    )


def _stop_touch(touch: MNTDevice) -> None:
    try:
        touch.stop()
    except Exception as exc:
        log.debug(f"停止 minitouch 连接失败: {exc}")


def _start_session(device: adbutils.AdbDevice) -> AdbSession:
    touch = MNTDevice(device.serial)
    try:
        size_output = str(device.shell(["wm", "size"]))
        # 例如 "Physical size: 1080x1920"
        match = re.search(r"(\d+)x(\d+)", size_output)
        if not match:
            raise RuntimeError(f"无法读取模拟器屏幕尺寸: {size_output}")
        width, height = int(match.group(1)), int(match.group(2))
        touch.real_width = width
        touch.real_height = height
        return AdbSession(device, touch, width, height, native_landscape=int(touch.connection.max_x) > 1440)
    except Exception:
        _stop_touch(touch)
        raise


class AdbDevice:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.endpoint: str | None = None
        self.session: AdbSession | None = None

    @property
    def is_open(self) -> bool:
        return self.session is not None

    def _adb_port(self) -> int:
        return int(cfg.simulator_port)

    def _connect_attempts(self) -> int:
        return 3

    def _launch_emulator_and_connect(self, endpoint: str, last_message: str) -> str:
        """
        连不上时启动模拟器并等它连上，返回最后一次 adb 的回复。默认不启动。
        """
        return last_message

    def _after_adb_connected(self, device: adbutils.AdbDevice) -> None:
        """
        拿到设备后、建立触控通道前调用。
        """

    def _can_restart_emulator(self) -> bool:
        return False

    def _restart_emulator(self, reason: Exception) -> None:
        raise NotImplementedError

    def _connect_adb(self) -> str:
        endpoint = build_adb_endpoint(cfg.simulator_host, self._adb_port())
        attempts = self._connect_attempts()
        last_message = ""
        for attempt in range(attempts):
            last_message = try_adb_connect(endpoint, ADB_CONNECT_TIMEOUT)
            # Connected to 127.0.0.1:59865
            # Already connected to 127.0.0.1:59865
            if adb_connect_succeeded(last_message):
                log.debug(f"成功连接至:{endpoint},连接信息: {last_message}")
                return endpoint
            log.warning(f"连接模拟器失败 ({attempt + 1}/{attempts}): endpoint={endpoint}, response={last_message}")
            sleep(1)

        last_message = self._launch_emulator_and_connect(endpoint, last_message)
        if not adb_connect_succeeded(last_message):
            raise RuntimeError(f"无法通过 ADB 连接模拟器 {endpoint}: {last_message or 'ADB 未返回原因'}")
        return endpoint

    def _disconnect_adb(self) -> None:
        if self.endpoint is None:
            return
        try:
            for _ in range(3):
                msg = adb.disconnect(self.endpoint)
                if "disconnected" in msg.lower():
                    log.debug(f"成功断开连接于:{self.endpoint},连接信息: {msg}")
                    break
        except Exception as exc:
            log.debug(f"断开模拟器 ADB 连接失败: endpoint={self.endpoint}, error={exc}")

    def _try_restart_emulator(self, reason: Exception) -> Exception | None:
        """
        重启模拟器，成功返回 None，失败返回重启时的异常。
        """
        self.endpoint = None
        try:
            self._restart_emulator(reason)
        except Exception as restart_error:
            log.error(f"重启无响应的模拟器失败: {restart_error}")
            return restart_error
        return None

    def open(self) -> AdbSession:
        with self._lock:
            if self.session is not None:
                return self.session
            restarted_emulator = False
            adb_error_attempts = 0
            while True:
                try:
                    if self.endpoint is None:
                        self.endpoint = self._connect_adb()
                    device = adb.device(self.endpoint)
                    self._after_adb_connected(device)
                    self.session = _start_session(device)
                    log.debug(f"已连接模拟器 {self.endpoint}")
                    return self.session
                except AdbError as e:
                    last_error: Exception = e
                    adb_error_attempts += 1
                    log.error(
                        f"获取模拟器设备失败，ADB 错误: {e}，正在尝试重新连接 "
                        f"({adb_error_attempts}/{ADB_INITIALIZATION_ERROR_LIMIT})"
                    )
                    self._disconnect_adb()
                    self.endpoint = None
                    if adb_error_attempts < ADB_INITIALIZATION_ERROR_LIMIT:
                        sleep(1)
                        continue
                    if restarted_emulator or not self._can_restart_emulator():
                        break
                    restarted_emulator = True
                    log.warning("检测到模拟器 ADB 无响应，连续三次重连失败")
                    if (restart_error := self._try_restart_emulator(e)) is not None:
                        last_error = restart_error
                        break
                    adb_error_attempts = 0
                except Exception as e:
                    last_error = e
                    if restarted_emulator or not self._can_restart_emulator() or not is_recoverable_connection_error(e):
                        log.error(f"初始化模拟器时出现未知异常: {e}")
                        break
                    restarted_emulator = True
                    if (restart_error := self._try_restart_emulator(e)) is not None:
                        last_error = restart_error
                        break
            raise RuntimeError(f"无法连接到模拟器设备: {last_error}") from last_error

    def close(self) -> None:
        with self._lock:
            if self.session is not None:
                _stop_touch(self.session.touch)
            self._disconnect_adb()
            self.session = None
            self.endpoint = None

    def reconnect(self, reason: str) -> bool:
        with self._lock:
            if not bool(cfg.get_value("adb_reconnect_on_error", True)):
                return False
            log.warning(f"检测到模拟器连接失效，正在重建ADB/minitouch连接: {reason}")
            self.close()
            sleep(1)
            self.open()
            return True

    def call(self, action: str, func: Callable[[AdbSession], T]) -> T:
        """
        在已连接的设备上执行 `func`；连接失效时按设置重建一次连接再重试。
        """
        session = self.open()
        try:
            return func(session)
        except Exception as e:
            if not is_recoverable_connection_error(e) or not self.reconnect(f"{action}: {e}"):
                raise
            log.info(f"模拟器连接已重建，重试操作: {action}")
            return func(self.open())

    def screenshot(self) -> "np.ndarray":
        return self.call("截图", lambda s: screencap(s.adb))

    def start_game(self) -> None:
        try:
            self.call("启动游戏", lambda s: launch_game(s.adb))
        except Exception as e:
            log.error(f"启动游戏失败，失败原因为{str(e)}")
            log.error("启动游戏失败，请确认是否安装了Limbus Company，五秒后将重新尝试启动")
            try:
                packages = self.call("获取应用列表", lambda s: s.adb.list_packages())
                log.debug(f"获取到的应用列表列表：{packages}")
            except Exception as e:
                log.error(f"获取应用列表失败，失败原因为{str(e)}")
            sleep(5)
            self.call("启动游戏", lambda s: launch_game(s.adb))

    def stop_game(self) -> bool:
        # 停止游戏包而不是前台应用：游戏在后台时前台可能是桌面启动器
        self.call("关闭游戏", lambda s: s.adb.app_stop(GAME_PACKAGE))
        return True

    def is_game_running(self) -> bool:
        return self.call("检查游戏存活", lambda s: get_foreground_package(s.adb)) == GAME_PACKAGE

    def close_emulator(self) -> None:
        raise RuntimeError("当前模拟器类型不支持整机关闭")
