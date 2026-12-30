import os
import webbrowser
from time import sleep, time

import psutil

from module.config import cfg
from utils.os_flags import IS_WINDOWS
from utils.singletonmeta import SingletonMeta

if IS_WINDOWS:
    import win32gui


def my_session_id() -> int:
    """当前进程所在的 Windows 会话 ID。"""
    import ctypes
    sid = ctypes.c_uint32()
    ctypes.windll.kernel32.ProcessIdToSessionId(os.getpid(), ctypes.byref(sid))
    return int(sid.value)


def terminate_named_process(target_process_name, termination_timeout=10, *, executable=None):
    """只结束属于当前用户和当前会话的同名进程，不误杀其它桌面的游戏。

    移植自 March7thAssistant module/game/local.py 的同名方法。
    """
    import getpass

    import win32ts

    current_user = getpass.getuser()
    session_id = my_session_id()
    expected_path = os.path.normcase(os.path.abspath(executable)) if executable else None
    success = False
    for proc in psutil.process_iter(attrs=["pid", "name", "username"]):
        try:
            name = proc.info["name"]
            user = (proc.info["username"] or "").split("\\")[-1]
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
        if not name or target_process_name.lower() not in name.lower() or user != current_user:
            continue
        try:
            if win32ts.ProcessIdToSessionId(proc.pid) != session_id:
                continue
            if expected_path and os.path.normcase(proc.exe()) != expected_path:
                continue
            proc.terminate()
            try:
                proc.wait(timeout=termination_timeout)
            except psutil.TimeoutExpired:
                proc.kill()
                proc.wait(timeout=3)
            success = True
        except Exception:
            continue
    return success


class Game(metaclass=SingletonMeta):
    # 桌面分身拉起游戏前的确认回调，由 app 层注册（避免 module 层 import app）。
    _twin_launch_confirm_callback = None

    @classmethod
    def set_twin_launch_confirm_callback(cls, callback) -> None:
        """注册分身游戏启动确认回调，签名为 callback(payload) -> None。"""
        cls._twin_launch_confirm_callback = callback

    def __init__(self, logger):
        self.game_path = cfg.game_path
        self.game_url = "steam://rungameid/1973530"
        self.log = logger
        self.process_name = cfg.game_process_name
        self.game_path_exists = True
        self.last_check_time = None
        self.check_in_short_time = 0
        # 桌面分身的 Steam 接管确认：每个进程只问一次，避免一次任务里
        # init_game 和 screen.init_handle 各拉一次游戏时弹两次框。
        self._twin_launch_confirmed = False

    def check_game_alive(self):
        """检查游戏是否存活：进程与主窗口都在才算存活。

        仅有进程不等于游戏正常——崩溃残留的"僵尸进程"没有窗口，
        会骗过启动逻辑导致永远无法真正重启，这里顺手清理。
        刚启动的游戏还没来得及创建窗口，给宽限期避免误杀。
        """
        # 主桌面和分身都只认本会话的进程。跨会话同名进程一律跳过，
        # 否则任意一边都可能把另一边的游戏当僵尸进程杀掉。
        import win32ts

        my_session = my_session_id()

        for proc in psutil.process_iter(["name", "pid"]):
            try:
                # 获取进程的可执行文件名（如 "notepad.exe"）
                proc_name = proc.info["name"]
                # 精确匹配进程名（区分大小写，取决于系统）
                if self.process_name in proc_name:
                    # 跨会话进程一律跳过，主桌面和分身都不能杀掉对方的游戏。
                    try:
                        if win32ts.ProcessIdToSessionId(proc.pid) != my_session:
                            self.log.debug(f"跳过其它会话的游戏进程 {proc.pid}")
                            continue
                    except Exception:
                        continue
                    if win32gui.FindWindow("UnityWndClass", cfg.game_title_name):
                        self.log.debug(f"游戏已启动：{self.process_name}，进程ID：{proc.pid}")
                        return True
                    if time() - proc.create_time() < 180:
                        # 正在启动的游戏进程窗口尚未创建，视为存活
                        return True
                    # 进程在但窗口长期缺失 = 僵尸进程，清理后以便重新启动
                    self.log.warning(f"发现无窗口的僵尸游戏进程 {proc.pid}，正在清理")
                    psutil.Process(proc.pid).kill()
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                # 忽略已终止、无权限或僵尸进程
                continue
        return False

    def start_game(self) -> bool:
        """启动游戏（主桌面与分身都适用）。

        分身里优先用 Steam 会话对象桥接拉起游戏（复用主桌面登录态、不碰主桌面
        Steam），桥接不可用时才回退 steam:// → game_path。无论哪种方式，主桌面
        开着的游戏都会被关闭，因此分身拉起游戏前先弹确认，取消则中止任务、
        释放游戏控制锁。
        跨会话互斥交给 GameControlLock，不再靠 check_game_config 拦。
        """
        from utils.desktop_twin_env import in_desktop_twin
        if in_desktop_twin() and not self._twin_launch_confirmed:
            from threading import Event

            from module.my_error.my_error import withOutGameWinError

            result = {"launch": True}
            event = Event()
            # 确认框由 app 层注册的回调触发；无头模式下未注册则直接放行。
            callback = self._twin_launch_confirm_callback
            if callback is not None:
                callback((result, event))
                # 没有 GUI 槽接收（无头/脚本模式）时别永久阻塞任务线程
                if not event.wait(120):
                    self.log.warning("桌面分身：等待游戏启动确认超时，任务中止并释放锁")
                    raise withOutGameWinError("等待分身游戏启动确认超时")
            if not result["launch"]:
                self.log.info("桌面分身：用户选择先不拉起游戏，任务中止并释放锁")
                raise withOutGameWinError("已取消在分身中拉起游戏")
            # 确认一次就够：同一次任务里后续 start_game 不再弹窗。
            self._twin_launch_confirmed = True

        if self.check_game_alive():
            if self.last_check_time is None or time() - self.last_check_time > 60:
                self.last_check_time = time()
                self.check_in_short_time = 0
            else:
                self.check_in_short_time += 1
            if self.check_in_short_time > 5:
                from tasks.base.retry import kill_game

                kill_game()
                self.check_in_short_time = 0
            else:
                return True

        if not os.path.exists(self.game_path):
            self.log.error(f"游戏路径不存在：{self.game_path}，使用steam命令启动...")
            self.game_path_exists = False

        # 桌面分身：只能用主桌面 Steam 的命名对象桥接启动游戏，游戏直接复用
        # 主桌面的登录态。桥接不可用时绝不回退 steam:// —— 分身会话内打开
        # steam://rungameid/... 会新起一个 Steam 进程，单实例机制会接管/挤掉
        # 主桌面的 Steam（实测会打断主桌面正在玩的游戏）。此时中止任务，
        # 让用户回主桌面启动或重试桥接，而不是拉起新的 Steam。
        # 桥接实现来自 Small-tailqwq 的 AAALC（GPL-3.0），来源见
        # utils/steam_session_bridge.py 文件头。
        if in_desktop_twin():
            from module.my_error.my_error import withOutGameWinError
            from utils.steam_session_bridge import find_game_executable, try_bridged_launch

            # 配置里的默认 C 盘路径在很多机器上不存在；自动从 Steam 注册表和
            # libraryfolders.vdf 定位真实路径，确保桥接有可用的 exe。
            exe_path = find_game_executable(self.game_path, log=self.log) or self.game_path
            if not os.path.exists(exe_path):
                self.log.error(
                    f"桌面分身：无法定位游戏可执行文件（配置路径 {self.game_path}，探测路径 {exe_path}），"
                    "为避免抢占主桌面 Steam，不在分身内打开 steam://，请在主桌面启动游戏后重试"
                )
                raise withOutGameWinError("桌面分身：未找到游戏可执行文件，请在主桌面启动游戏")
            self.game_path = exe_path
            self.game_path_exists = True
            try:
                bridged_pid = try_bridged_launch(exe_path, log=self.log)
            except Exception as error:
                self.log.warning(f"桌面分身：Steam 对象桥接失败：{error}")
                bridged_pid = None
            if bridged_pid:
                sleep(5)
                return True
            # 桥接不可用：不回退 steam://，中止任务并给出明确指引。
            self.log.error(
                "桌面分身：Steam 对象桥接未成功，为避免抢占主桌面 Steam，"
                "不在分身内打开 steam://，请在主桌面启动游戏或检查桥接后重试"
            )
            raise withOutGameWinError("桌面分身：Steam 桥接失败，请在主桌面启动游戏后重试")

        try:
            # 调用系统打开该 URL（会触发 Steam 启动游戏）
            webbrowser.open(self.game_url)
            self.log.info("使用steam命令启动游戏")
            sleep(5)
            if not self.check_game_alive() and self.game_path_exists:
                os.startfile(self.game_path)
                self.log.info(f"游戏启动：{self.game_path}")
            return True
        except Exception as e:
            self.log.error(f"启动游戏时发生错误：{e}")
        return False
