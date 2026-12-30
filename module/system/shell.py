"""
运行外部系统命令。
"""

import subprocess

from module.logger import log


def run_command(command: list[str]) -> int:
    """
    运行命令 `command` 并返回退出码，失败时把输出记进日志。
    """
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or f"exit={result.returncode}"
        log.warning(f"命令执行失败 {' '.join(command)}: {detail}")
    return result.returncode
