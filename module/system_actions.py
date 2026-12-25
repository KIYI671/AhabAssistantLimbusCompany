import os
import threading
import time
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
from module.system.power import apply_power_keep_awake, run_power_action
from module.system.shell import run_command

__all__ = [
    "apply_power_keep_awake",
    "autodaily_exit_to_after_completion_config",
    "execute_after_completion",
    "get_after_completion_config",
    "is_exit_pending",
    "set_after_completion_config",
    "suspend_completion_actions",
]

_completion_actions_suspended = threading.Event()
# 脚本线程结束前发布退出意图，主窗口不能把关机倒计时当作可安装更新的空闲期。
_exit_pending = threading.Event()
# Windows 关机倒计时为 30 秒，留 5 秒缓冲；若用户执行 shutdown /a 取消关机，窗口期满后自动恢复。
_SHUTDOWN_BLOCK_SECONDS = 35.0
_shutdown_block_until = 0.0


def is_exit_pending() -> bool:
    """是否已触发退出 AALC 或处于关机倒计时窗口内（只读）。"""
    return _exit_pending.is_set() or time.monotonic() < _shutdown_block_until


def suspend_completion_actions(suspended: bool) -> None:
    """排队期间仅抑制执行阶段的收尾动作，不修改用户保存的配置。"""
    if suspended:
        _completion_actions_suspended.set()
    else:
        _completion_actions_suspended.clear()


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


def _action_exit_game() -> None:
    from module.game_and_screen import game_process, screen

    if os.name != "nt":
        log.info("跳过退出游戏：仅支持 Windows")
        return

    if cfg.get_value("simulator", False):
        if cfg.get_value("simulator_type", 0) == 0:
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
        hwnd = getattr(screen.handle, "hwnd", 0)
        if hwnd:
            try:
                import win32process
            except ImportError:
                win32process = None
            if win32process is not None:
                _, pid = win32process.GetWindowThreadProcessId(hwnd)
                ret = run_command(["taskkill", "/F", "/PID", str(pid)])
                if ret == 0:
                    log.info("已执行：退出游戏")
                    return
        # 兜底：按进程名结束
        game_process_name = cfg.get_value("game_process_name", "")
        ret = run_command(["taskkill", "/F", "/IM", game_process_name])
        if ret == 0:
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
    if simulator_type == 0:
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


def execute_after_completion(actions: Iterable[str], power_action: str) -> bool:
    """
    执行结束后动作。
    返回值表示是否需要退出 AALC（由 exit_aalc 动作决定）。
    """
    if os.name != "nt":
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

    global _shutdown_block_until
    try:
        power_started = run_power_action(normalized_power.value)
        if power_started and normalized_power == POWER_ACTION_SHUTDOWN:
            _shutdown_block_until = time.monotonic() + _SHUTDOWN_BLOCK_SECONDS
    except Exception:
        log.exception("执行电源动作失败")

    if should_exit_aalc:
        _exit_pending.set()
    return should_exit_aalc
