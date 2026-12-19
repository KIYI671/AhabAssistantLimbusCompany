import re
import threading
from time import sleep, time
from typing import Callable, TypeVar

import cv2
import numpy as np
from adbutils import adb
from adbutils.errors import AdbError

from module.automation.input_handlers.simulator.bluestacks_control import (
    BLUESTACKS_SIMULATOR_TYPE,
    BlueStacksLauncher,
    is_local_adb_host,
)
from module.config import cfg
from module.controller.adb.input import AdbConnection
from module.controller.adb.pyminitouch import MNTDevice
from module.controller.adb.touch_geometry import TouchDeviceError, parse_wm_size
from module.logger import log
from utils.adb_endpoint import build_adb_endpoint

T = TypeVar("T")
ADB_CONNECT_TIMEOUT = 10.0
BLUESTACKS_ADB_POLL_TIMEOUT = 2.0
ADB_GAME_STATE_TIMEOUT = 5.0
ADB_GAME_START_TIMEOUT = 15.0
ADB_INITIALIZATION_ERROR_LIMIT = 3
BLUESTACKS_BOOT_ADB_ERROR_LIMIT = 3
BLUESTACKS_BOOT_OFFLINE_GRACE_SECONDS = 30


def _adb_connect_succeeded(message: str) -> bool:
    normalized = message.strip().lower()
    return normalized.startswith(("connected to ", "already connected to "))


class BlueStacksAdbUnresponsiveError(RuntimeError):
    """BlueStacks is running, but its Android ADB transport does not answer commands."""


class SimulatorControl:
    connection_device = None
    _connection_lock = threading.RLock()

    @classmethod
    def get_connection(cls):
        """返回唯一连接；连接重建期间等待，避免并发启动多个 minitouch。"""
        with cls._connection_lock:
            if cls.connection_device is None:
                cls()
            return cls.connection_device

    @staticmethod
    def clean_connect():
        with SimulatorControl._connection_lock:
            if SimulatorControl.connection_device is None:
                return
            try:
                SimulatorControl.connection_device.simulator_control.stop()
            except Exception as e:
                log.debug(f"清理minitouch连接失败: {e}")
            try:
                SimulatorControl.connection_device.adb_disconnect()
            except Exception as e:
                log.debug(f"断开ADB连接失败: {e}")
            SimulatorControl.connection_device = None

    def __init__(self) -> None:
        self.game_package_name = "com.ProjectMoon.LimbusCompany"
        with SimulatorControl._connection_lock:
            self._clear_connection_state()
            if SimulatorControl.connection_device is None:
                self.get_simulator()

    @staticmethod
    def _is_recoverable_connection_error(error: Exception) -> bool:
        if isinstance(error, TouchDeviceError):
            return False
        message = str(error).casefold()
        return isinstance(error, (AdbError, TimeoutError, BlueStacksAdbUnresponsiveError)) or any(
            marker.casefold() in message
            for marker in (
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
        )

    def _is_local_bluestacks(self) -> bool:
        return self.is_bluestacks and is_local_adb_host(cfg.simulator_host)

    def _clear_connection_state(self) -> None:
        self.simulator_device = None
        self.simulator_control = None
        self.simulator_port = None
        self.simulator_size = None
        self.bluestacks_launcher = None
        self.bluestacks_instance = None
        self.is_bluestacks = False
        if SimulatorControl.connection_device is self:
            SimulatorControl.connection_device = None

    def _restart_unresponsive_local_bluestacks(self, reason: Exception) -> None:
        launcher = self.bluestacks_launcher or BlueStacksLauncher.discover()
        instance = self.bluestacks_instance or launcher.resolve_instance(
            str(cfg.get_value("bluestacks_instance_name", "")),
            int(cfg.simulator_port),
        )
        log.warning(
            f"BlueStacks 5 实例 {instance.name} 的 ADB 连续无响应，"
            f"将完整重启实例后重建连接: {reason}"
        )
        try:
            if getattr(self, "simulator_control", None) is not None:
                self.simulator_control.stop()
        except Exception as exc:
            log.debug(f"重启蓝叠前停止 minitouch 失败: {exc}")
        self._clear_connection_state()
        launcher.close(instance)
        sleep(2)

    def reconnect(self, reason: str) -> bool:
        with SimulatorControl._connection_lock:
            if not bool(cfg.get_value("adb_reconnect_on_error", True)):
                return False

            log.warning(f"检测到模拟器连接失效，正在重建ADB/minitouch连接: {reason}")
            try:
                if getattr(self, "simulator_control", None) is not None:
                    self.simulator_control.stop()
            except Exception as e:
                log.debug(f"停止旧minitouch连接失败: {e}")
            try:
                self.adb_disconnect()
            except Exception as e:
                log.debug(f"断开旧ADB连接失败: {e}")

            self._clear_connection_state()
            sleep(1)
            self.get_simulator()
            return True

    def call_with_reconnect(self, action: str, func: Callable[[], T]) -> T:
        try:
            return func()
        except Exception as e:
            if not self._is_recoverable_connection_error(e) or not self.reconnect(f"{action}: {e}"):
                raise
            log.info(f"模拟器连接已重建，重试操作: {action}")
            return func()

    def start_game(self):
        def _start_game():
            if self.simulator_device is None:
                self.get_simulator()
            self._start_game_via_adb()

        try:
            self.call_with_reconnect("启动游戏", _start_game)
        except Exception as e:
            log.error(f"启动游戏失败，失败原因为{str(e)}")
            log.error("启动游戏失败，请确认是否安装了Limbus Company，五秒后将重新尝试启动")
            try:
                packages = self.call_with_reconnect("获取应用列表", lambda: self.simulator_device.list_packages())
                log.debug(f"获取到的应用列表列表：{packages}")
            except Exception as e:
                log.error(f"获取应用列表失败，失败原因为{str(e)}")
            sleep(5)
            self.call_with_reconnect("启动游戏", _start_game)

    def _start_game_via_adb(self) -> None:
        activities = self.simulator_device.shell(
            ["dumpsys", "activity", "activities"],
            timeout=ADB_GAME_STATE_TIMEOUT,
        )
        foreground_pattern = rf"mResumedActivity:.*\s{re.escape(self.game_package_name)}/"
        if re.search(foreground_pattern, activities):
            log.debug("游戏已在模拟器前台运行，跳过重复启动")
            return

        self.simulator_device.shell(
            [
                "monkey",
                "-p",
                self.game_package_name,
                "-c",
                "android.intent.category.LAUNCHER",
                "1",
            ],
            timeout=ADB_GAME_START_TIMEOUT,
        )

    def _wait_for_android_boot(self) -> None:
        timeout = max(1, int(cfg.start_emulator_timeout))
        deadline = time() + timeout
        attempt = 0
        consecutive_adb_errors = 0
        last_adb_error: Exception | None = None
        offline_since: float | None = None
        while (remaining := deadline - time()) > 0:
            try:
                completed = self.simulator_device.shell(["getprop", "sys.boot_completed"], timeout=5).strip()
                consecutive_adb_errors = 0
                offline_since = None
                if completed == "1":
                    return
            except Exception as exc:
                consecutive_adb_errors += 1
                last_adb_error = exc
                is_transient_offline = "device offline" in str(exc).casefold()
                if is_transient_offline and offline_since is None:
                    offline_since = time()
                offline_grace_expired = (
                    not is_transient_offline
                    or offline_since is None
                    or time() - offline_since >= BLUESTACKS_BOOT_OFFLINE_GRACE_SECONDS
                )
                if consecutive_adb_errors >= BLUESTACKS_BOOT_ADB_ERROR_LIMIT and offline_grace_expired:
                    raise BlueStacksAdbUnresponsiveError(
                        "BlueStacks ADB 启动状态检查连续失败 "
                        f"{consecutive_adb_errors} 次: {last_adb_error}"
                    ) from exc
            attempt += 1
            if attempt % 10 == 0:
                elapsed = min(timeout, int(timeout - max(remaining, 0)))
                log.info(f"正在等待 BlueStacks 5 Android 系统就绪 ({elapsed}/{timeout}s)")
            sleep(min(1, remaining))
        raise RuntimeError(f"BlueStacks 5 Android 系统启动超时 ({timeout}s)")

    def adb_connect(self):
        """连接设置中指定的本地或远程 ADB TCP 设备。"""
        host = cfg.simulator_host
        port = int(cfg.simulator_port)
        self.is_bluestacks = cfg.simulator_type == BLUESTACKS_SIMULATOR_TYPE
        should_auto_start_bluestacks = self._is_local_bluestacks()
        if should_auto_start_bluestacks:
            self.bluestacks_launcher = BlueStacksLauncher.discover()
            self.bluestacks_instance = self.bluestacks_launcher.resolve_instance(
                str(cfg.get_value("bluestacks_instance_name", "")),
                port,
            )
            port = self.bluestacks_instance.adb_port
        else:
            self.bluestacks_launcher = None
            self.bluestacks_instance = None

        self.simulator_port = build_adb_endpoint(host, port)
        last_message = ""
        initial_attempts = 1 if should_auto_start_bluestacks else 3
        for attempt in range(initial_attempts):
            try:
                msg = adb.connect(self.simulator_port, timeout=ADB_CONNECT_TIMEOUT)
                last_message = str(msg)
            except Exception as exc:
                last_message = str(exc)
            # Connected to 127.0.0.1:59865
            # Already connected to 127.0.0.1:59865
            if _adb_connect_succeeded(last_message):
                log.debug(f"成功连接至:{self.simulator_port},连接信息: {last_message}")
                return
            log.warning(
                f"连接模拟器失败 ({attempt + 1}/{initial_attempts}): "
                f"endpoint={self.simulator_port}, response={last_message}"
            )
            sleep(1)

        if should_auto_start_bluestacks:
            self.bluestacks_launcher.launch(self.bluestacks_instance)
            timeout = max(1, int(cfg.start_emulator_timeout))
            deadline = time() + timeout
            attempt = 0
            while (remaining := deadline - time()) > 0:
                sleep(min(1, remaining))
                remaining = deadline - time()
                try:
                    msg = adb.connect(
                        self.simulator_port,
                        timeout=max(0.1, min(BLUESTACKS_ADB_POLL_TIMEOUT, remaining)),
                    )
                    last_message = str(msg)
                except Exception as exc:
                    last_message = str(exc)
                if _adb_connect_succeeded(last_message):
                    log.info(
                        f"BlueStacks 5 实例 {self.bluestacks_instance.name} 已启动，"
                        f"ADB 已连接至 {self.simulator_port}"
                    )
                    return
                attempt += 1
                if attempt % 10 == 0:
                    elapsed = min(timeout, int(timeout - max(remaining, 0)))
                    log.info(f"正在等待 BlueStacks 5 启动 ({elapsed}/{timeout}s)")
        raise RuntimeError(f"无法通过 ADB 连接模拟器 {self.simulator_port}: {last_message or 'ADB 未返回原因'}")

    def adb_disconnect(self):
        if self.simulator_port is None:
            return
        try:
            for _ in range(3):
                msg = adb.disconnect(self.simulator_port)
                # Connected to 127.0.0.1:59865
                # Already connected to 127.0.0.1:59865
                if "disconnected" in msg.lower():
                    log.debug(f"成功断开连接于:{self.simulator_port},连接信息: {msg}")
                    break
        except Exception as exc:
            log.debug(f"断开模拟器 ADB 连接失败: endpoint={self.simulator_port}, error={exc}")

    def close_simulator(self) -> None:
        """Close the selected local BlueStacks instance."""
        if getattr(cfg, "simulator_type", 10) != BLUESTACKS_SIMULATOR_TYPE:
            raise RuntimeError("当前模拟器类型不支持整机关闭")
        if not is_local_adb_host(cfg.simulator_host):
            raise RuntimeError("远程蓝叠仅支持 ADB 连接，不能关闭远程主机上的模拟器")

        launcher = self.bluestacks_launcher or BlueStacksLauncher.discover()
        instance = self.bluestacks_instance or launcher.resolve_instance(
            str(cfg.get_value("bluestacks_instance_name", "")),
            int(cfg.simulator_port),
        )
        if getattr(self, "simulator_control", None) is not None:
            try:
                self.simulator_control.stop()
            except Exception as exc:
                log.debug(f"关闭蓝叠前停止 minitouch 失败: {exc}")
        self.adb_disconnect()
        launcher.close(instance)
        self._clear_connection_state()

    def get_simulator(self):
        if self.simulator_device is not None:
            return self.simulator_device

        last_error: Exception | None = None
        restarted_unresponsive_bluestacks = False
        adb_error_attempts = 0
        while True:
            try:
                if self.simulator_port is None:
                    self.adb_connect()

                self.simulator_device = adb.device(self.simulator_port)

                if self.is_bluestacks:
                    self._wait_for_android_boot()
                    self._start_game_via_adb()

                # 提取目标设备的序列号
                target_serial = self.simulator_device.serial

                # 通过序列号获取设备对象
                self.simulator_control = MNTDevice(target_serial)

                # 自然方向的分辨率（如 1080x1920），旋转方向在每次手势前读取
                self.simulator_size = parse_wm_size(self.simulator_device.shell(["wm", "size"]))

                SimulatorControl.connection_device = self

                log.debug("连接成功，已将模拟器实例记录至 SimulatorControl.connection_device")

                return self.simulator_device
            except TouchDeviceError:
                self.simulator_device = None
                raise
            except AdbError as e:
                last_error = e
                adb_error_attempts += 1
                log.error(
                    f"获取模拟器设备失败，ADB 错误: {e}，正在尝试重新连接 "
                    f"({adb_error_attempts}/{ADB_INITIALIZATION_ERROR_LIMIT})"
                )
                try:
                    self.adb_disconnect()
                except Exception:
                    pass
                self.simulator_device = None
                self.simulator_port = None

                if (
                    adb_error_attempts >= ADB_INITIALIZATION_ERROR_LIMIT
                    and not restarted_unresponsive_bluestacks
                    and self._is_local_bluestacks()
                ):
                    restarted_unresponsive_bluestacks = True
                    log.warning("检测到本地 BlueStacks ADB 无响应，连续三次重连失败")
                    try:
                        self._restart_unresponsive_local_bluestacks(e)
                    except Exception as restart_error:
                        last_error = restart_error
                        log.error(f"重启无响应的 BlueStacks 5 实例失败: {restart_error}")
                        break
                    adb_error_attempts = 0
                    continue

                if adb_error_attempts >= ADB_INITIALIZATION_ERROR_LIMIT:
                    break
                sleep(1)
            except Exception as e:
                last_error = e
                if (
                    not restarted_unresponsive_bluestacks
                    and self._is_local_bluestacks()
                    and self._is_recoverable_connection_error(e)
                ):
                    restarted_unresponsive_bluestacks = True
                    try:
                        self._restart_unresponsive_local_bluestacks(e)
                    except Exception as restart_error:
                        last_error = restart_error
                        log.error(f"重启无响应的 BlueStacks 5 实例失败: {restart_error}")
                        break
                    continue
                log.error(f"初始化模拟器时出现未知异常: {e}")
                break

        if last_error is not None:
            raise RuntimeError(f"无法连接到模拟器设备: {last_error}") from last_error

        raise RuntimeError("无法连接到模拟器设备，原因未知")

    def screenshot(self):
        def _screenshot():
            if self.simulator_device is None:
                self.get_simulator()
            data = self.simulator_device.shell(["screencap", "-p"], stream=False, encoding=None)
            if len(data) < 500:
                raise RuntimeError(f"意外截图: {data}")
            image = np.frombuffer(data, np.uint8)
            image = cv2.imdecode(image, cv2.IMREAD_COLOR)
            if image is None:
                raise RuntimeError("截图解码失败")
            return cv2.cvtColor(image, cv2.COLOR_BGR2RGB)

        return self.call_with_reconnect("截图", _screenshot)

    def run_input(self, action: str, send: Callable[[AdbConnection], None]) -> None:
        """
        向 `send` 传入当前完整的 `AdbConnection`，并在连接失效时重连后重试一次。

        重连会同时替换 ADB、minitouch 和分辨率，重试时会传入新连接，因此 `send` 每次都必须使用参数传入的连接，不能保存旧连接。
        """

        def attempt() -> None:
            # 重连会同时替换 ADB、minitouch 和分辨率，每次尝试都要取同一组。
            with self._connection_lock:
                device = self.get_simulator()
                if self.simulator_control is None or self.simulator_size is None:
                    raise RuntimeError("无法读取模拟器触控设备或分辨率")
                connection = AdbConnection(device, self.simulator_control, self.simulator_size)
            send(connection)

        self.call_with_reconnect(action, attempt)

    def clear_mnt(self):
        self.simulator_control.stop()

    def close_current_app(self):
        if self.simulator_device is None:
            self.get_simulator()
        self.call_with_reconnect("关闭游戏", lambda: self.simulator_device.app_stop(self.game_package_name))

    def check_game_alive(self) -> bool:
        """检查游戏是否存活
        Returns:
            bool: True表示游戏存活，False表示游戏未启动或已退出
        """
        if self.simulator_device is None:
            self.get_simulator()
        package = self.call_with_reconnect("检查游戏存活", lambda: self.simulator_device.app_current().package)
        if package != self.game_package_name:
            return False
        return True
