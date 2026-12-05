"""迁移前备份原文件，并记下这次升级了什么，留给主窗口提示一次。

记录写在备份目录里而不是内存里：main.py 在提权重启之前就加载了配置，做迁移的进程不一定是显示界面的进程。
"""

from __future__ import annotations

import json
import shutil
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from time import strftime

# 后缀不能是 .yaml：config_backup 顶层的 *.yaml 会被当作配置备份来恢复和轮换删除
NOTICE_FILE = "pending_migration_notice.json"


@dataclass
class MigrationNotice:
    backup_dir: str
    upgraded: list[str] = field(default_factory=list)
    dropped_keywords: list[str] = field(default_factory=list)


def _read_notice(backup_root: Path) -> MigrationNotice | None:
    try:
        return MigrationNotice(**json.loads((backup_root / NOTICE_FILE).read_text(encoding="utf-8")))
    except (FileNotFoundError, ValueError, TypeError):
        return None


def record_migration(
    backup_root: Path,
    source: Path,
    restore_as: str,
    upgraded: Iterable[str],
    dropped_keywords: Iterable[str] = (),
) -> None:
    """在覆盖 source 之前调用：原样复制到备份目录下的 restore_as（相对 AALC 目录的路径）。

    提示还没显示之前的多次迁移共用一个备份目录，同一个文件只复制第一次。
    """
    notice = _read_notice(backup_root) or MigrationNotice(
        str(backup_root / f"pre-migration-{strftime('%Y%m%d_%H%M%S')}")
    )
    target = Path(notice.backup_dir) / restore_as
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
    notice.upgraded = sorted({*notice.upgraded, *upgraded})
    notice.dropped_keywords = sorted({*notice.dropped_keywords, *dropped_keywords})
    (backup_root / NOTICE_FILE).write_text(json.dumps(asdict(notice), ensure_ascii=False), encoding="utf-8")


def take_pending_notice(backup_root: Path) -> MigrationNotice | None:
    """取出还没提示过的迁移记录；取出后就不会再返回。"""
    notice = _read_notice(backup_root)
    if notice is not None:
        (backup_root / NOTICE_FILE).unlink()
    return notice
