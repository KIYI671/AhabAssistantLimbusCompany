import ctypes
import os
import shutil
import subprocess
import threading
from collections.abc import Iterable

from module.after_completion_types import (
    ACTION_EXIT_AALC,
    ACTION_EXIT_EMULATOR,
    ACTION_EXIT_GAME,
    POWER_ACTION_HIBERNATE,
    POWER_ACTION_LOCK,
    POWER_ACTION_NONE,
    POWER_ACTION_SHUTDOWN,
    POWER_ACTION_SLEEP,
    normalize_after_actions,
    normalize_after_completion_config,
    normalize_power_action,
)
from module.config import cfg
from module.logger import log
from module.platform_compat import IS_LINUX, IS_WINDOWS

# SetThreadExecutionState 常量
_ES_CONTINUOUS = 0x80000000
_ES_SYSTEM_REQUIRED = 0x00000001
_ES_DISPLAY_REQUIRED = 0x00000002
_power_keep_awake_lock = threading.Lock()
# SetThreadExecutionState 绑定调用线程，因此这里不能用单个全局 depth 表达状态。
_power_keep_awake_depths: dict[int, int] = {}
# Linux 下以 systemd-inhibit 子进程持有抑制锁
_linux_inhibit_process: subprocess.Popen | None = None
_linux_inhibit_depth = 0
_completion_actions_suspended = threading.Event()


def suspend_completion_actions(suspended: bool) -> None:
    """排队期间仅抑制执行阶段的收尾动作，不修改用户保存的配置。"""
    if suspended:
        _completion_actions_suspended.set()
    else:
        _completion_actions_suspended.clear()


def _set_thread_execution_state(state: int) -> None:
    result = ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint32(state))
    if result == 0:
        raise ctypes.WinError()


def _update_keep_awake_depth(delta: int) -> tuple[int, int]:
    # 启用与释放必须在同一线程配对，避免误清理其他线程的执行状态。
    thread_id = threading.get_ident()
    with _power_keep_awake_lock:
        previous_depth = _power_keep_awake_depths.get(thread_id, 0)
        current_depth = max(0, previous_depth + delta)
        if current_depth == 0:
            _power_keep_awake_depths.pop(thread_id, None)
        else:
            _power_keep_awake_depths[thread_id] = current_depth
        return previous_depth, current_depth


def _run_command_result(command: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(command, capture_output=True, text=True, check=False)


def _run_command(command: list[str]) -> int:
    result = _run_command_result(command)
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or f"exit={result.returncode}"
        log.warning(f"命令执行失败 {' '.join(command)}: {detail}")
    return result.returncode


def get_after_completion_config() -> tuple[list[str], str]:
    # 纯读用户配置：界面摘要与编辑器都依赖它，运行期抑制只在 execute_after_completion 生效。
    # 统一在这里做规范化，避免 UI/任务层各自处理动作协议。
    return normalize_after_completion_config(
        cfg.get_value("after_completion_actions", []),
        cfg.get_value("after_completion_power_action", POWER_ACTION_NONE),
    )


def set_after_completion_config(actions: Iterable[str] | None, power_action: str | None) -> None:
    normalized_actions, normalized_power = normalize_after_completion_config(actions, power_action)
    cfg.set_value("after_completion_actions", normalized_actions)
    cfg.set_value("after_completion_power_action", normalized_power)


def autodaily_exit_to_after_completion_config(exit_setting: list[bool] | tuple[bool, ...]) -> tuple[list[str], str]:
    """
    将 autodaily_task_exit([exit_game, exit_aalc, sleep, hibernate, shutdown, lock, exit_emulator]) 转换为统一动作配置。
    """
    values = list(exit_setting) if isinstance(exit_setting, (list, tuple)) else []
    original_len = len(values)
    while len(values) < 7:
        values.append(False)

    actions: list[str] = []
    if values[0]:
        actions.append(ACTION_EXIT_GAME)
        if original_len < 7:
            actions.append(ACTION_EXIT_EMULATOR)
    if original_len >= 7 and values[6]:
        actions.append(ACTION_EXIT_EMULATOR)
    if values[1]:
        actions.append(ACTION_EXIT_AALC)

    power_action = POWER_ACTION_NONE
    if values[5]:
        power_action = POWER_ACTION_LOCK
    elif values[4]:
        power_action = POWER_ACTION_SHUTDOWN
    elif values[3]:
        power_action = POWER_ACTION_HIBERNATE
    elif values[2]:
        power_action = POWER_ACTION_SLEEP

    return actions, power_action


def apply_power_keep_awake(enable: bool) -> None:
    """
    使用 SetThreadExecutionState 阻止系统休眠和关闭显示器。
    状态绑定在调用线程上，线程结束时由 Windows 自动回收，无需手动 CloseHandle。
    这里按线程维护深度计数，避免跨线程共享全局状态导致错误释放。
    """
    if IS_LINUX:
        _apply_linux_power_keep_awake(enable)
        return
    if os.name != "nt":
        return

    try:
        if enable:
            previous_depth, _ = _update_keep_awake_depth(1)
            if previous_depth == 0:
                state = _ES_CONTINUOUS | _ES_SYSTEM_REQUIRED | _ES_DISPLAY_REQUIRED
                _set_thread_execution_state(state)
                log.info("已启用运行时防息屏和保持显示器常亮")
        else:
            previous_depth, current_depth = _update_keep_awake_depth(-1)
            if previous_depth > 0 and current_depth == 0:
                _set_thread_execution_state(_ES_CONTINUOUS)
                log.info("已恢复系统默认息屏策略")
    except Exception:
        log.exception("设置防息屏状态失败")

def _apply_linux_power_keep_awake(enable: bool) -> None:
    global _linux_inhibit_process, _linux_inhibit_depth

    try:
        with _power_keep_awake_lock:
            if enable:
                if _linux_inhibit_depth == 0:
                    executable = shutil.which("systemd-inhibit")
                    if executable is None:
                        log.warning("未找到 systemd-inhibit，无法阻止系统休眠/息屏")
                        return
                    _linux_inhibit_process = subprocess.Popen(
                        [executable, "--what=sleep:idle", "sleep", "infinity"],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                _linux_inhibit_depth += 1
            elif _linux_inhibit_depth:
                _linux_inhibit_depth -= 1
                if _linux_inhibit_depth == 0:
                    process, _linux_inhibit_process = _linux_inhibit_process, None
                    if process is not None and process.poll() is None:
                        process.terminate()
                        process.wait(timeout=5)
    except Exception:
        log.exception("设置 Linux 防息屏状态失败")



def _action_exit_game() -> None:
    from module.game_and_screen import game_process, screen
    from module.platform_compat import IS_WINDOWS, kill_pid, kill_process_by_name

    if cfg.get_value("simulator", False):
        if cfg.get_value("simulator_type", 0) == 0 and IS_WINDOWS:
            from module.automation.input_handlers.simulator.mumu_control import (
                MumuControl,
            )

            if MumuControl.connection_device is not None:
                MumuControl.connection_device.close_current_app()
        else:
            from module.automation.input_handlers.simulator.simulator_control import (
                SimulatorControl,
            )

            if SimulatorControl.connection_device is not None:
                SimulatorControl.connection_device.close_current_app()
        log.info("已执行：退出游戏（模拟器）")
        return

    if not game_process.check_game_alive():
        log.info("跳过退出游戏：游戏进程未运行")
        return

    try:
        # 优先按窗口反查进程，失败时按进程名兜底
        pid = getattr(screen.handle, "pid", 0)
        if pid and kill_pid(pid):
            log.info("已执行：退出游戏")
            return
        # 兜底：按进程名结束
        game_process_name = cfg.get_value("game_process_name", "")
        if kill_process_by_name(game_process_name):
            log.info("已执行：退出游戏（进程名兜底）")
        else:
            log.warning("退出游戏失败：未找到可关闭进程或权限不足")
    except Exception:
        log.exception("退出游戏失败")


def _action_exit_emulator() -> None:
    if not cfg.get_value("simulator", False):
        log.info("跳过退出模拟器：当前未启用模拟器模式")
        return
    simulator_type = cfg.get_value("simulator_type", 0)
    if simulator_type == 0 and IS_WINDOWS:
        from module.automation.input_handlers.simulator.mumu_control import (
            MumuControl,
        )

        if MumuControl.connection_device is not None:
            MumuControl.connection_device.close_simulator()
            log.info("已执行：退出 MuMu 模拟器")
        else:
            log.info("跳过退出 MuMu：未建立连接")
    elif simulator_type == 1:
        from module.automation.input_handlers.simulator.simulator_control import (
            SimulatorControl,
        )

        if SimulatorControl.connection_device is not None:
            SimulatorControl.connection_device.close_simulator()
            log.info("已执行：退出 BlueStacks 5 模拟器")
        else:
            log.info("跳过退出 BlueStacks 5：未建立连接")
    else:
        log.error("退出模拟器失败：暂不支持非 MuMu 模拟器的整机关闭")


def _action_power(power_action: str) -> None:
    if power_action == POWER_ACTION_NONE:
        return
    if power_action == POWER_ACTION_SLEEP:
        if IS_WINDOWS:
            ok = _run_command(["rundll32.exe", "powrprof.dll,SetSuspendState", "Sleep"]) == 0
        else:
            ok = _run_command(["systemctl", "suspend"]) == 0
        if ok:
            log.info("已执行：睡眠")
        return
    if power_action == POWER_ACTION_HIBERNATE:
        if IS_WINDOWS:
            ok = _run_command(["rundll32.exe", "powrprof.dll,SetSuspendState", "Hibernate"]) == 0
        else:
            ok = _run_command(["systemctl", "hibernate"]) == 0
        if ok:
            log.info("已执行：休眠")
        return
    if power_action == POWER_ACTION_SHUTDOWN:
        if IS_WINDOWS:
            ok = _run_command(["shutdown", "/s", "/t", "30"]) == 0
        else:
            ok = _run_command(["shutdown", "-h", "+1"]) == 0
        if ok:
            log.info("已执行：关机（稍后）")
        return
    if power_action == POWER_ACTION_LOCK:
        if IS_WINDOWS:
            if ctypes.windll.user32.LockWorkStation() == 0:
                log.warning("执行锁屏失败：LockWorkStation 返回 0")
            else:
                log.info("已执行：锁屏")
        else:
            if _run_command(["loginctl", "lock-session"]) == 0:
                log.info("已执行：锁屏")
            else:
                log.warning("执行锁屏失败：loginctl 不可用或返回错误")
        return
    log.warning(f"未知电源动作: {power_action}")


def execute_after_completion(actions: Iterable[str], power_action: str) -> bool:
    """
    执行结束后动作。
    返回值表示是否需要退出 AALC（由 exit_aalc 动作决定）。
    """
    if not IS_WINDOWS and not IS_LINUX:
        return False

    if _completion_actions_suspended.is_set():
        # 队列中仍有等待启动的任务：整体跳过本次收尾，
        # 避免退出 AALC / 关机 / 关模拟器打断后续排队任务。
        log.info("仍有排队中的自动任务，跳过本次结束后的收尾动作")
        return False

    normalized_actions = normalize_after_actions(actions)
    normalized_power = normalize_power_action(power_action)
    should_exit_aalc = ACTION_EXIT_AALC in normalized_actions

    for action in normalized_actions:
        if action == ACTION_EXIT_GAME:
            _action_exit_game()
        elif action == ACTION_EXIT_EMULATOR:
            _action_exit_emulator()
        elif action == ACTION_EXIT_AALC:
            # 在 finally 中统一退出，避免提前中断后续动作执行
            continue

    try:
        _action_power(normalized_power.value)
    except Exception:
        log.exception("执行电源动作失败")

    return should_exit_aalc
