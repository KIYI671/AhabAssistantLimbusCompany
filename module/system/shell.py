import subprocess

from module.logger import log


def run_command(command: list[str]) -> int:
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        detail = result.stderr.strip() or result.stdout.strip() or f"exit={result.returncode}"
        log.warning(f"命令执行失败 {' '.join(command)}: {detail}")
    return result.returncode
