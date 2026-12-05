"""升级旧格式之前备份原文件。"""

from __future__ import annotations

import shutil
from collections.abc import Iterable, Mapping
from pathlib import Path
from time import strftime

from module.logger import log

# 队伍设置和主题包权重分两次备份；同一次启动放进同一个目录，退回旧版时只用复制一个文件夹
_DIR_NAME = f"pre-migration-{strftime('%Y%m%d_%H%M%S')}"


def back_up_before_migration(backup_root: Path, sources: Mapping[str, Path], upgraded: Iterable[str]) -> None:
    """在覆盖原文件之前调用。

    sources 的键是相对 AALC 目录的路径（备份目录里按它摆放），值是要复制的文件。
    """
    backup_dir = backup_root / _DIR_NAME
    for restore_as, source in sources.items():
        target = backup_dir / restore_as
        # 加载失败后会从每日备份重试，不能让后来的内容盖掉最早的原文件
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    log.info(
        f"升级旧格式的{'、'.join(sorted(upgraded))}，原文件已备份到 AALC 目录下的 {backup_dir}。"
        "要退回旧版 AALC，请先把备份文件夹里的内容复制回 AALC 目录覆盖。"
    )
