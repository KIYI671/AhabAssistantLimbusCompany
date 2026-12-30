"""
BlueStacks 5 的 ADB 连接：在通用 ADB 连接前后加上本机实例的启动、等待安卓开机、
ADB 无响应时整机重启，以及关闭实例。远程主机上的 BlueStacks 只能连接，不能启停。
"""

from time import sleep, time

import adbutils

from module.config import cfg
from module.logger import log

from ..adb.device import AdbDevice, AdbUnresponsiveError, adb_connect_succeeded, launch_game, try_adb_connect
from .launcher import BlueStacksInstance, BlueStacksLauncher, is_local_adb_host

ADB_POLL_TIMEOUT = 2.0
BOOT_ADB_ERROR_LIMIT = 3
BOOT_OFFLINE_GRACE_SECONDS = 30


class BlueStacksDevice(AdbDevice):
    def __init__(self) -> None:
        super().__init__()
        self._launcher: BlueStacksLauncher | None = None
        self._instance: BlueStacksInstance | None = None

    @staticmethod
    def _is_local() -> bool:
        return is_local_adb_host(cfg.simulator_host)

    def _resolve_instance(self) -> tuple[BlueStacksLauncher, BlueStacksInstance]:
        self._launcher = BlueStacksLauncher.discover()
        self._instance = self._launcher.resolve_instance(
            str(cfg.get_value("bluestacks_instance_name", "")),
            int(cfg.simulator_port),
        )
        return self._launcher, self._instance

    def _known_instance(self) -> tuple[BlueStacksLauncher, BlueStacksInstance]:
        if self._launcher is None or self._instance is None:
            return self._resolve_instance()
        return self._launcher, self._instance

    def _adb_port(self) -> int:
        if not self._is_local():
            return super()._adb_port()
        _, instance = self._resolve_instance()
        return instance.adb_port

    def _connect_attempts(self) -> int:
        return 1 if self._is_local() else 3

    def _launch_emulator_and_connect(self, endpoint: str, last_message: str) -> str:
        if not self._is_local():
            return last_message
        launcher, instance = self._known_instance()
        launcher.launch(instance)
        timeout = max(1, int(cfg.start_emulator_timeout))
        deadline = time() + timeout
        attempt = 0
        while (remaining := deadline - time()) > 0:
            sleep(min(1, remaining))
            remaining = deadline - time()
            last_message = try_adb_connect(endpoint, max(0.1, min(ADB_POLL_TIMEOUT, remaining)))
            if adb_connect_succeeded(last_message):
                log.info(f"BlueStacks 5 实例 {instance.name} 已启动，ADB 已连接至 {endpoint}")
                return last_message
            attempt += 1
            if attempt % 10 == 0:
                elapsed = min(timeout, int(timeout - max(remaining, 0)))
                log.info(f"正在等待 BlueStacks 5 启动 ({elapsed}/{timeout}s)")
        return last_message

    def _after_adb_connected(self, device: adbutils.AdbDevice) -> None:
        self._wait_for_android_boot(device)
        launch_game(device)

    @staticmethod
    def _wait_for_android_boot(device: adbutils.AdbDevice) -> None:
        timeout = max(1, int(cfg.start_emulator_timeout))
        deadline = time() + timeout
        attempt = 0
        consecutive_adb_errors = 0
        offline_since: float | None = None
        while (remaining := deadline - time()) > 0:
            try:
                completed = str(device.shell(["getprop", "sys.boot_completed"], timeout=5)).strip()
                consecutive_adb_errors = 0
                offline_since = None
                if completed == "1":
                    return
            except Exception as exc:
                consecutive_adb_errors += 1
                # 刚开机时 ADB 会短暂报 device offline，给它一段宽限时间
                is_transient_offline = "device offline" in str(exc).casefold()
                if is_transient_offline and offline_since is None:
                    offline_since = time()
                offline_grace_expired = (
                    not is_transient_offline
                    or offline_since is None
                    or time() - offline_since >= BOOT_OFFLINE_GRACE_SECONDS
                )
                if consecutive_adb_errors >= BOOT_ADB_ERROR_LIMIT and offline_grace_expired:
                    raise AdbUnresponsiveError(
                        f"BlueStacks ADB 启动状态检查连续失败 {consecutive_adb_errors} 次: {exc}"
                    ) from exc
            attempt += 1
            if attempt % 10 == 0:
                elapsed = min(timeout, int(timeout - max(remaining, 0)))
                log.info(f"正在等待 BlueStacks 5 Android 系统就绪 ({elapsed}/{timeout}s)")
            sleep(min(1, remaining))
        raise RuntimeError(f"BlueStacks 5 Android 系统启动超时 ({timeout}s)")

    def _can_restart_emulator(self) -> bool:
        return self._is_local()

    def _restart_emulator(self, reason: Exception) -> None:
        launcher, instance = self._known_instance()
        log.warning(f"BlueStacks 5 实例 {instance.name} 的 ADB 连续无响应，将完整重启实例后重建连接: {reason}")
        launcher.close(instance)
        sleep(2)

    def close_emulator(self) -> None:
        if not self._is_local():
            raise RuntimeError("远程蓝叠仅支持 ADB 连接，不能关闭远程主机上的模拟器")
        launcher, instance = self._known_instance()
        self.close()
        launcher.close(instance)
