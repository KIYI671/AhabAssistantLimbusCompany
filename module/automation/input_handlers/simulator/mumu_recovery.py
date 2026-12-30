"""MuMu 模拟器输入通道自愈与原子恢复操作。

本模块仅依赖标准库与项目现有依赖，确保非 Windows 平台导入安全（遵循 IS_WINDOWS 规范）。
所有外部进程 / ADB / IPC 调用均带有显式超时，避免恢复路径自身阻塞。
"""

from __future__ import annotations

import json
import subprocess
import time
from typing import Any, Callable

from module.logger import log
from utils.os_flags import IS_WINDOWS

DEFAULT_IPC_TIMEOUT = 3.0
DEFAULT_ADB_TIMEOUT = 8.0
DEFAULT_COMMAND_TIMEOUT = 10.0
DEFAULT_LAUNCH_TIMEOUT = 60.0
DEFAULT_GAME_PACKAGE = "com.ProjectMoon.LimbusCompany"


def _no_window_flags() -> int:
    if not IS_WINDOWS:
        return 0
    return getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


def _default_subprocess_runner(
    cmd: list[str],
    *,
    timeout: float = DEFAULT_COMMAND_TIMEOUT,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        creationflags=_no_window_flags(),
        check=False,
    )


def _resolve_controller(controller: Any | None) -> Any | None:
    if controller is not None:
        return controller
    try:
        from module.automation.input_handlers.simulator.mumu_control import MumuControl

        return MumuControl.connection_device
    except Exception:
        return None


def _resolve_adb_client(adb_client: Any | None) -> Any | None:
    if adb_client is not None:
        return adb_client
    try:
        from adbutils import adb

        return adb
    except Exception:
        return None


class MumuRecovery:
    """针对 MuMu 模拟器的原子恢复操作集合。

    允许通过构造参数注入 `adb_client`、`subprocess_runner` 与 `sleep_fn`，
    便于脱离真实模拟器与 Windows 环境进行确定性测试。
    """

    def __init__(
        self,
        controller: Any | None = None,
        *,
        adb_client: Any | None = None,
        subprocess_runner: Callable[..., subprocess.CompletedProcess[str]] | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
        ipc_timeout: float = DEFAULT_IPC_TIMEOUT,
        adb_timeout: float = DEFAULT_ADB_TIMEOUT,
        command_timeout: float = DEFAULT_COMMAND_TIMEOUT,
    ) -> None:
        self._controller = controller
        self._adb_client = adb_client
        self._subprocess_runner = subprocess_runner or _default_subprocess_runner
        self._sleep = sleep_fn
        self.ipc_timeout = max(0.5, float(ipc_timeout))
        self.adb_timeout = max(1.0, float(adb_timeout))
        self.command_timeout = max(1.0, float(command_timeout))

    @property
    def controller(self) -> Any | None:
        return _resolve_controller(self._controller)

    def _get_adb(self) -> Any | None:
        return _resolve_adb_client(self._adb_client)

    def _get_adb_address(self, ctrl: Any) -> str:
        port = getattr(ctrl, "port", None)
        if isinstance(port, str) and ":" in port:
            return port
        getter = getattr(ctrl, "get_mumu_adb_port", None)
        if callable(getter):
            try:
                resolved = getter()
                if resolved:
                    ctrl.port = resolved
                    return str(resolved)
            except Exception as exc:
                log.warning(f"[MumuRecovery] 获取 MuMu ADB 端口失败，回退默认端口计算: {exc}")
        instance_num = int(getattr(ctrl, "multi_instance_number", 0) or 0)
        return f"127.0.0.1:{instance_num * 32 + 16384}"

    def _get_adb_device(self, ctrl: Any) -> Any | None:
        device = getattr(ctrl, "device", None)
        if device is not None:
            return device
        adb_mod = self._get_adb()
        if adb_mod is None:
            return None
        addr = self._get_adb_address(ctrl)
        device = adb_mod.device(addr)
        ctrl.device = device
        return device

    def _reconnect_adb_channel(self, ctrl: Any) -> bool:
        adb_mod = self._get_adb()
        if adb_mod is None:
            log.warning("[MumuRecovery] adbutils 不可用，跳过 ADB 重连")
            return False

        addr = self._get_adb_address(ctrl)
        ctrl.device = None
        try:
            disconnect_msg = adb_mod.disconnect(addr)
            log.debug(f"[MumuRecovery] adb disconnect {addr}: {disconnect_msg}")
        except Exception as exc:
            log.debug(f"[MumuRecovery] adb disconnect {addr} 忽略异常: {exc}")

        try:
            connect_msg = str(adb_mod.connect(addr, timeout=self.adb_timeout))
            log.info(f"[MumuRecovery] adb connect {addr}: {connect_msg}")
            if "connected" in connect_msg.lower():
                ctrl.device = adb_mod.device(addr)
                return True
            return False
        except TypeError:
            # 兼容不支持 timeout 关键字参数的旧版本或测试桩
            try:
                connect_msg = str(adb_mod.connect(addr))
                log.info(f"[MumuRecovery] adb connect {addr}: {connect_msg}")
                if "connected" in connect_msg.lower():
                    ctrl.device = adb_mod.device(addr)
                    return True
                return False
            except Exception as exc:
                log.warning(f"[MumuRecovery] adb connect {addr} 失败: {exc}")
                return False
        except Exception as exc:
            log.warning(f"[MumuRecovery] adb connect {addr} 失败: {exc}")
            return False

    def release_stuck_touch(self) -> bool:
        """强制补发安全抬手（touch_up），解除拖拽或点击异常导致的触摸按死。"""
        ctrl = self.controller
        if ctrl is None:
            log.warning("[MumuRecovery] release_stuck_touch: 当前无可用的 MuMu 控制器")
            return False

        lib = getattr(ctrl, "lib", None)
        connect_id = getattr(ctrl, "connect_id", 0)
        display_id = getattr(ctrl, "display_id", 0)
        if lib is None or not connect_id:
            log.debug("[MumuRecovery] release_stuck_touch: NemuIpc 未连接，跳过抬手补发")
            return False

        try:
            touch_up_fn = getattr(lib, "nemu_input_event_touch_up", None)
            if touch_up_fn is None:
                return False
            ev_run_sync = getattr(ctrl, "ev_run_sync", None)
            if callable(ev_run_sync):
                ret = ev_run_sync(touch_up_fn, connect_id, display_id, timeout=self.ipc_timeout)
            else:
                ret = touch_up_fn(connect_id, display_id)
            if ret != 0:
                log.warning(f"[MumuRecovery] 强制补发 touch_up 返回非零错误码: {ret}")
                return False
            log.info("[MumuRecovery] 已强制补发安全抬手 (touch_up)")
            return True
        except Exception as exc:
            log.warning(f"[MumuRecovery] 强制补发 touch_up 失败: {exc}")
            return False

    def reconnect_input(self, *, reconnect_adb: bool = True, refresh_display: bool = True) -> bool:
        """安全释放并重建 NemuIpc 连接、刷新 display_id，必要时重建 ADB 连接。"""
        ctrl = self.controller
        if ctrl is None:
            log.warning("[MumuRecovery] reconnect_input: 当前无可用的 MuMu 控制器")
            return False

        log.info("[MumuRecovery] 开始重建 MuMu 输入通道...")

        # 1. 若有卡死的截图调用链，先换血，避免 disconnect/connect 堵在旧锁上
        swap_fn = getattr(ctrl, "_swap_stuck_capture_state_if_needed", None)
        if callable(swap_fn):
            try:
                swap_fn()
            except Exception as exc:
                log.debug(f"[MumuRecovery] 刷新截图执行器状态异常: {exc}")

        # 2. 安全释放旧的 NemuIpc 连接
        if getattr(ctrl, "connect_id", 0):
            try:
                ctrl.disconnect()
            except Exception as exc:
                log.warning(f"[MumuRecovery] 断开旧 NemuIpc 连接异常（已强制清零 connect_id）: {exc}")
                ctrl.connect_id = 0

        # 3. 必要时先重连 ADB
        if reconnect_adb:
            self._reconnect_adb_channel(ctrl)

        # 4. 确保 DLL 已加载并重建 NemuIpc 连接
        try:
            if getattr(ctrl, "lib", None) is None and callable(getattr(ctrl, "load_dll", None)):
                ctrl.load_dll()
            ctrl.connect()
        except Exception as exc:
            log.error(f"[MumuRecovery] 重建 NemuIpc 连接失败: {exc}")
            return False

        # 5. 刷新 display_id 与分辨率
        if refresh_display and callable(getattr(ctrl, "get_resolution", None)):
            try:
                ctrl.get_resolution()
            except Exception as exc:
                current_display = getattr(ctrl, "display_id", 0)
                if current_display != 0:
                    log.warning(
                        f"[MumuRecovery] 使用 display_id={current_display} 获取分辨率失败 ({exc})，"
                        "重置 display_id=0 后重试"
                    )
                    ctrl.display_id = 0
                    try:
                        ctrl.get_resolution()
                    except Exception as retry_exc:
                        log.error(f"[MumuRecovery] 重置 display_id=0 后获取分辨率仍失败: {retry_exc}")
                        return False
                else:
                    log.error(f"[MumuRecovery] 刷新模拟器分辨率失败: {exc}")
                    return False

        log.info(
            f"[MumuRecovery] MuMu 输入通道重建成功 "
            f"(connect_id={getattr(ctrl, 'connect_id', 0)}, display_id={getattr(ctrl, 'display_id', 0)})"
        )
        return True

    def fallback_adb_tap(self, x: int | float, y: int | float) -> bool:
        """当 NemuIpc 连续报错或无响应时，临时降级使用 `adb shell input tap` 兜底点击。"""
        ctrl = self.controller
        if ctrl is None:
            log.warning("[MumuRecovery] fallback_adb_tap: 当前无可用的 MuMu 控制器")
            return False

        ix, iy = int(x), int(y)
        cmd = f"input tap {ix} {iy}"

        for attempt in range(2):
            device = self._get_adb_device(ctrl)
            if device is None:
                if attempt == 0 and self._reconnect_adb_channel(ctrl):
                    continue
                log.error("[MumuRecovery] fallback_adb_tap 失败：无可用 ADB 设备")
                return False

            try:
                try:
                    output = device.shell(cmd, timeout=self.adb_timeout)
                except TypeError:
                    output = device.shell(cmd)
                output_text = str(output or "").strip()
                if "error" in output_text.lower() or "failed" in output_text.lower():
                    raise RuntimeError(f"ADB shell 返回错误: {output_text}")
                log.info(f"[MumuRecovery] 已通过 ADB 兜底点击 ({ix}, {iy})")
                return True
            except Exception as exc:
                log.warning(f"[MumuRecovery] ADB 兜底点击 ({ix}, {iy}) 第 {attempt + 1} 次失败: {exc}")
                if attempt == 0:
                    self._reconnect_adb_channel(ctrl)

        return False

    def restart_game_via_adb(
        self,
        package_name: str | None = None,
        *,
        wait_seconds: float = 2.0,
    ) -> bool:
        """通过 ADB 强杀并重新启动游戏。"""
        ctrl = self.controller
        if ctrl is None:
            log.warning("[MumuRecovery] restart_game_via_adb: 当前无可用的 MuMu 控制器")
            return False

        pkg = package_name or getattr(ctrl, "game_package_name", DEFAULT_GAME_PACKAGE)

        for attempt in range(2):
            device = self._get_adb_device(ctrl)
            if device is None:
                if attempt == 0 and self._reconnect_adb_channel(ctrl):
                    continue
                log.error("[MumuRecovery] restart_game_via_adb 失败：无可用 ADB 设备")
                return False

            try:
                if callable(getattr(device, "app_stop", None)):
                    device.app_stop(pkg)
                else:
                    device.shell(f"am force-stop {pkg}")
                if wait_seconds > 0:
                    self._sleep(wait_seconds)
                if callable(getattr(device, "app_start", None)):
                    device.app_start(pkg)
                else:
                    device.shell(f"monkey -p {pkg} -c android.intent.category.LAUNCHER 1")
                log.info(f"[MumuRecovery] 已通过 ADB 重启游戏: {pkg}")
                return True
            except Exception as exc:
                log.warning(f"[MumuRecovery] ADB 重启游戏第 {attempt + 1} 次失败: {exc}")
                if attempt == 0:
                    self._reconnect_adb_channel(ctrl)

        return False

    def _query_mumu_launch_status(self, exe_path: str, instance_number: int) -> str:
        proc = self._subprocess_runner(
            [exe_path, "info", "-v", str(instance_number)],
            timeout=self.command_timeout,
        )
        if proc.returncode != 0 or not (proc.stdout or "").strip():
            return "unknown"
        try:
            info = json.loads(proc.stdout)
        except json.JSONDecodeError:
            return "unknown"
        if "player_state" in info:
            return str(info["player_state"])
        if info.get("is_android_started") or info.get("is_process_started"):
            return "start_finished"
        return "not_launched"

    def restart_mumu_instance(
        self,
        *,
        shutdown_wait: float = 3.0,
        launch_timeout: float = DEFAULT_LAUNCH_TIMEOUT,
        poll_interval: float = 2.0,
    ) -> bool:
        """当 ADB 本身失联或游戏反复卡死时，通过 MuMuManager.exe 重启对应模拟器实例。"""
        if not IS_WINDOWS and self._subprocess_runner is _default_subprocess_runner:
            log.warning("[MumuRecovery] 非 Windows 平台不支持通过 MuMuManager.exe 重启模拟器")
            return False

        ctrl = self.controller
        if ctrl is None:
            log.warning("[MumuRecovery] restart_mumu_instance: 当前无可用的 MuMu 控制器")
            return False

        exe_path = getattr(ctrl, "exe_path", None)
        if not exe_path and callable(getattr(ctrl, "mumu_control_api_backend", None)):
            try:
                ctrl.mumu_control_api_backend()
                exe_path = getattr(ctrl, "exe_path", None)
            except Exception as exc:
                log.warning(f"[MumuRecovery] 重新探测 MuMuManager.exe 路径失败: {exc}")

        if not exe_path:
            log.error("[MumuRecovery] 未找到 MuMuManager.exe 路径，无法重启模拟器实例")
            return False

        instance_number = int(getattr(ctrl, "multi_instance_number", 0) or 0)
        log.warning(f"[MumuRecovery] 准备通过 MuMuManager.exe 重启实例 #{instance_number}")

        # 断开现有 IPC/ADB 句柄
        if getattr(ctrl, "connect_id", 0):
            try:
                ctrl.disconnect()
            except Exception:
                ctrl.connect_id = 0
        ctrl.device = None

        try:
            shutdown_proc = self._subprocess_runner(
                [exe_path, "control", "-v", str(instance_number), "shutdown"],
                timeout=self.command_timeout,
            )
            if shutdown_proc.returncode != 0:
                log.warning(
                    f"[MumuRecovery] shutdown 返回非零码 {shutdown_proc.returncode}: "
                    f"{(shutdown_proc.stderr or shutdown_proc.stdout or '').strip()}"
                )
        except Exception as exc:
            log.warning(f"[MumuRecovery] 执行 MuMuManager shutdown 异常: {exc}")

        if shutdown_wait > 0:
            self._sleep(shutdown_wait)

        try:
            launch_proc = self._subprocess_runner(
                [exe_path, "control", "-v", str(instance_number), "launch"],
                timeout=self.command_timeout,
            )
            if launch_proc.returncode != 0:
                log.error(
                    f"[MumuRecovery] launch 返回非零码 {launch_proc.returncode}: "
                    f"{(launch_proc.stderr or launch_proc.stdout or '').strip()}"
                )
                return False
        except Exception as exc:
            log.error(f"[MumuRecovery] 执行 MuMuManager launch 失败: {exc}")
            return False

        deadline = time.monotonic() + max(1.0, float(launch_timeout))
        started = False
        while time.monotonic() < deadline:
            try:
                status = self._query_mumu_launch_status(exe_path, instance_number)
                if status == "start_finished":
                    started = True
                    break
            except Exception as exc:
                log.debug(f"[MumuRecovery] 查询模拟器启动状态异常: {exc}")
            self._sleep(max(0.1, float(poll_interval)))

        if not started:
            log.warning(f"[MumuRecovery] 等待 MuMu 实例 #{instance_number} 启动超时 ({launch_timeout:.0f}s)")

        return self.reconnect_input(reconnect_adb=True, refresh_display=True)


def release_stuck_touch(controller: Any | None = None, **kwargs: Any) -> bool:
    return MumuRecovery(controller, **kwargs).release_stuck_touch()


def reconnect_input(
    controller: Any | None = None,
    *,
    reconnect_adb: bool = True,
    refresh_display: bool = True,
    **kwargs: Any,
) -> bool:
    return MumuRecovery(controller, **kwargs).reconnect_input(
        reconnect_adb=reconnect_adb,
        refresh_display=refresh_display,
    )


def fallback_adb_tap(
    x: int | float,
    y: int | float,
    controller: Any | None = None,
    **kwargs: Any,
) -> bool:
    return MumuRecovery(controller, **kwargs).fallback_adb_tap(x, y)


def restart_game_via_adb(
    controller: Any | None = None,
    package_name: str | None = None,
    *,
    wait_seconds: float = 2.0,
    **kwargs: Any,
) -> bool:
    return MumuRecovery(controller, **kwargs).restart_game_via_adb(
        package_name=package_name,
        wait_seconds=wait_seconds,
    )


def restart_mumu_instance(
    controller: Any | None = None,
    *,
    shutdown_wait: float = 3.0,
    launch_timeout: float = DEFAULT_LAUNCH_TIMEOUT,
    **kwargs: Any,
) -> bool:
    return MumuRecovery(controller, **kwargs).restart_mumu_instance(
        shutdown_wait=shutdown_wait,
        launch_timeout=launch_timeout,
    )
