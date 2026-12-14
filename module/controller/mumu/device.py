"""
MuMu 12 设备：用 MuMuManager 拉起实例，连上 nemu IPC 和 ADB；游戏启停走 ADB，截图走 nemu IPC。
"""

from time import sleep

from adbutils import AdbDevice, AdbError, adb

from module.config import cfg
from module.logger import log
from module.my_error.my_error import userStopError

from ..android import GAME_PACKAGE
from ..foreground import get_foreground_package
from .capture import NemuScreenCapture
from .manager import MuMuManager, default_adb_endpoint
from .nemu_ipc import NemuIpc, NemuIpcError

ADB_CONNECT_ROUNDS = 3
ADB_CONNECT_ATTEMPTS = 3
ADB_ENDPOINT_RETRIES = 3
START_GAME_RESTART_EVERY = 5


class MumuDevice:
    def __init__(self, instance: int) -> None:
        self.manager = MuMuManager(instance)
        self.ipc = NemuIpc(self.manager)
        self._capture = NemuScreenCapture(self.ipc)
        self._adb: AdbDevice | None = None
        self._opened = False
        self._app_list_logged = False
        self._start_game_failures = 0

    @property
    def is_open(self) -> bool:
        return self._opened

    def open(self) -> None:
        self.manager.locate()
        if self.manager.exe_path:
            log.debug(f"MumuDevice.open: exe_path 已初始化 -> {self.manager.exe_path}")
        else:
            log.warning("MumuDevice.open: exe_path 未初始化, 将由 start() 异常 fallback 重试")
        self.start()
        self.adb_connect()
        self._opened = True

    def close(self) -> None:
        self._opened = False
        if self.ipc.connect_id == 0:
            return
        try:
            self.ipc.disconnect()
        finally:
            self.adb_disconnect()

    def start(self) -> None:
        manager = self.manager
        try:
            log.debug(f"开始启动MUMU模拟器实例编号{manager.instance}")
            if manager.app_keptlive():
                log.info("检测到启用了应用后台保活功能，即将关闭")
                if manager.launch_status() == "start_finished":
                    log.info("检测到模拟器处于启用状态，为关闭应用后台保活，需执行重启")
                    manager.shutdown()
                manager.disable_app_keptlive()
            else:
                log.debug("未启用应用后台保活功能,可正常运行")
            manager.launch()
            for _ in range(cfg.start_emulator_timeout):
                sleep(1)
                if manager.launch_status() == "start_finished":
                    log.debug("start: 模拟器启动状态确认为 start_finished")
                    break
            else:
                log.warning(f"start: 模拟器启动等待超时 ({cfg.start_emulator_timeout}s), 状态可能仍为未启动")
            self.adb_endpoint()
            self.ipc.load_dll()
            log.debug(f"MUMU模拟器编号{manager.instance}启动完成")
            self.ipc.connect()
        except userStopError:
            raise
        except NemuIpcError as e:
            self.ipc.record_connect_failure()
            log.warning(f"start: 启动过程异常 ({type(e).__name__}: {e}), 触发 fallback 重试")
            manager.locate()
            self.start()
        except Exception as e:
            self.ipc.connect_failures = 0
            log.warning(f"start: 启动过程异常 ({type(e).__name__}: {e}), 触发 fallback 重试")
            manager.locate()
            self.start()

    def adb_endpoint(self, _depth: int = 0) -> str:
        try:
            return self.manager.adb_endpoint()
        except userStopError:
            raise
        except Exception as e:
            if _depth >= ADB_ENDPOINT_RETRIES:
                log.warning(f"读取 MuMu ADB 地址重试耗尽 ({ADB_ENDPOINT_RETRIES}轮)，使用默认端口计算")
                return default_adb_endpoint(self.manager.instance)
            log.debug(
                f"读取 MuMu ADB 地址异常 (轮次{_depth + 1}/{ADB_ENDPOINT_RETRIES}): {type(e).__name__}: {e}, "
                "触发 start() 重建后重试"
            )
            self.start()
            return self.adb_endpoint(_depth + 1)

    def adb_connect(self, _depth: int = 0) -> None:
        if _depth >= ADB_CONNECT_ROUNDS:
            log.error(f"ADB 连接重试次数已耗尽 ({ADB_CONNECT_ROUNDS}轮), 放弃连接，请检查模拟器 ADB 是否正常开启")
            return
        for attempt in range(ADB_CONNECT_ATTEMPTS):
            try:
                endpoint = self.adb_endpoint()
                log.debug(
                    f"尝试 ADB 连接 (轮次{_depth + 1}/{ADB_CONNECT_ROUNDS}, "
                    f"尝试{attempt + 1}/{ADB_CONNECT_ATTEMPTS}): {endpoint}"
                )
                msg = adb.connect(endpoint)
                if "connected" in msg:
                    log.debug(f"成功连接至:{endpoint},连接信息: {msg}")
                    return
                if "bad port" in msg:
                    log.error(f"ADB 连接失败，端口号{endpoint}不正确，可能是拼写错误或不规范")
            except Exception as e:
                log.debug(f"ADB 连接尝试异常 (轮次{_depth + 1}, 尝试{attempt + 1}): {type(e).__name__}: {e}")
        log.warning(
            f"ADB 连接全部{ADB_CONNECT_ATTEMPTS}次尝试失败 (轮次{_depth + 1}/{ADB_CONNECT_ROUNDS})，关闭模拟器并重试启动"
        )
        self.close_emulator()
        self.start()
        self.adb_connect(_depth + 1)

    def adb_disconnect(self) -> None:
        try:
            for _ in range(3):
                endpoint = self.adb_endpoint()
                msg = adb.disconnect(endpoint)
                if "disconnected" in msg:
                    log.debug(f"成功断开连接于:{endpoint},连接信息: {msg}")
                    break
                if "bad port" in msg:
                    log.error(f"断开连接失败，端口号{endpoint}不正确，可能是拼写错误或不规范")
        except Exception:
            pass

    def adb(self) -> AdbDevice:
        if self._adb is None:
            self._adb = adb.device(self.adb_endpoint())
        return self._adb

    def screenshot(self):
        return self._capture.screenshot()

    def start_game(self) -> None:
        device = self.adb()
        try:
            device.app_start(GAME_PACKAGE)
        except Exception as e:
            log.error(f"启动游戏失败，失败原因为{str(e)}")
            log.error(
                "启动游戏失败，请确认是否安装了Limbus Company，五秒后将重新尝试启动，每5次失败后将重启模拟器继续尝试"
            )
            if not self._app_list_logged:
                self._app_list_logged = True
                log.debug(f"获取到的应用列表列表：{self.manager.app_info()}")
            sleep(5)
            if self._start_game_failures > 0 and self._start_game_failures % START_GAME_RESTART_EVERY == 0:
                self.close_emulator()
                self.start()
            self._start_game_failures += 1
            self.start_game()

    def stop_game(self) -> bool:
        # 停止游戏包而不是前台应用：游戏在后台时前台可能是桌面启动器
        try:
            self.adb().app_stop(GAME_PACKAGE)
        except Exception as e:
            log.warning(f"关闭模拟器内的游戏失败: {type(e).__name__}: {e}")
            return False
        log.info("已关闭模拟器内的游戏")
        return True

    def current_package(self) -> str:
        for _ in range(3):
            try:
                package = get_foreground_package(self.adb())
            except AdbError as e:
                log.error(f"获取当前应用包名错误: {e}")
                continue
            log.debug(f"当前应用包名: {package}")
            return package
        return ""

    def is_game_running(self) -> bool:
        return self.current_package() == GAME_PACKAGE

    def close_emulator(self) -> None:
        self.manager.shutdown_as_user()
