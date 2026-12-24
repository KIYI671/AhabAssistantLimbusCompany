from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from module.after_completion_types import (
    LEGACY_AFTER_COMPLETION_TO_CONFIG,
    POWER_ACTION_NONE,
    normalize_after_completion_config,
)
from module.logger import log

DEFAULT_EXIT_TYPE = 5


@dataclass(frozen=True)
class StartRequest:
    start: bool = False
    schedule_id: str | None = None
    after_completion: tuple[tuple[str, ...], str] | None = None


def is_schedule_id(value: str) -> bool:
    return value.startswith("autodaily")


def legacy_exit_to_after_completion(exit_type: int) -> tuple[tuple[str, ...], str]:
    raw_actions, raw_power = LEGACY_AFTER_COMPLETION_TO_CONFIG.get(exit_type, ((), POWER_ACTION_NONE))
    actions, power_action = normalize_after_completion_config(raw_actions, raw_power)
    return tuple(actions), power_action


def parse_exit_value(value: str | None) -> tuple[int, bool]:
    if value is None:
        log.info("命令行参数 --exit 后缺少退出类型，默认为5, 即退出AALC")
        return DEFAULT_EXIT_TYPE, False
    try:
        exit_type = int(value)
    except ValueError:
        log.info("命令行参数 --exit 后缺少退出类型，默认为5, 即退出AALC")
        return DEFAULT_EXIT_TYPE, False
    if not 0 <= exit_type <= 8:
        log.error(f'命令行参数 --exit 后输入值"{value}"越界')
        return 0, True
    return exit_type, True


def parse_start_command(argv: Sequence[str]) -> StartRequest:
    start = False
    schedule_id: str | None = None
    after_completion: tuple[tuple[str, ...], str] | None = None
    args = list(argv[1:])
    index = 0
    while index < len(args):
        arg = args[index]
        index += 1
        if arg == "start":
            start = True
        elif arg == "--exit" and start:
            value = args[index] if index < len(args) else None
            if value is not None and is_schedule_id(value):
                schedule_id = value
                after_completion = None
                index += 1
                continue
            exit_type, consumed = parse_exit_value(value)
            index += int(consumed)
            schedule_id = None
            after_completion = legacy_exit_to_after_completion(exit_type)
    return StartRequest(start=start, schedule_id=schedule_id, after_completion=after_completion)
