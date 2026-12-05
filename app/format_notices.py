"""配置和文件格式相关的界面提示。"""

from PySide6.QtCore import QT_TRANSLATE_NOOP, QCoreApplication, Qt
from PySide6.QtWidgets import QWidget
from qfluentwidgets import InfoBarPosition

from app.card.messagebox_custom import BaseInfoBar
from module.config import cfg, theme_list
from module.config.legacy.migration_record import MigrationNotice, take_pending_notice

_UPGRADED_NAMES = {
    "team_system": QT_TRANSLATE_NOOP("FormatNotice", "队伍体系"),
    "opening_bonus": QT_TRANSLATE_NOOP("FormatNotice", "星光加成"),
    "theme_pack_weights": QT_TRANSLATE_NOOP("FormatNotice", "主题包权重"),
}
_SEPARATOR = QT_TRANSLATE_NOOP("FormatNotice", "、")
_UPGRADED = QT_TRANSLATE_NOOP("FormatNotice", "已升级：{parts}")
_BACKUP_DIR = QT_TRANSLATE_NOOP("FormatNotice", "原文件备份在 AALC 目录下的 {path}")
_ROLL_BACK = QT_TRANSLATE_NOOP("FormatNotice", "要退回旧版 AALC，请先把备份文件夹里的内容复制回 AALC 目录覆盖。")
_DROPPED = QT_TRANSLATE_NOOP("FormatNotice", "以下旧关键词不在对照表里，权重没有保留：{keywords}")
_MIGRATED_TITLE = QT_TRANSLATE_NOOP("BaseInfoBar", "旧设置已升级为新格式")
_UNREAD_FILES = QT_TRANSLATE_NOOP("FormatNotice", "以下文件是新版 AALC 写的，没有读取，也不会改动，请升级 AALC：")


def _translate(text: str) -> str:
    return QCoreApplication.translate("FormatNotice", text)


def _migration_message(notice: MigrationNotice) -> str:
    separator = _translate(_SEPARATOR)
    parts = separator.join(_translate(name) for part, name in _UPGRADED_NAMES.items() if part in notice.upgraded)
    lines = [
        _translate(_UPGRADED).format(parts=parts),
        _translate(_BACKUP_DIR).format(path=notice.backup_dir),
        _translate(_ROLL_BACK),
    ]
    if notice.dropped_keywords:
        lines.append(_translate(_DROPPED).format(keywords=separator.join(notice.dropped_keywords)))
    return "\n".join(lines)


def _show_until_closed(parent: QWidget, title: str, content: str) -> None:
    BaseInfoBar.warning(
        title=title,
        content=content,
        orient=Qt.Orientation.Vertical,
        isClosable=True,
        position=InfoBarPosition.TOP,
        duration=-1,
        parent=parent,
    )


def show_startup_notices(window: QWidget) -> None:
    """提示还没提示过的格式升级，以及启动时读不了的新版文件。装好翻译之后再调用。"""
    if notice := take_pending_notice(cfg.backup_path):
        _show_until_closed(window, _MIGRATED_TITLE, _migration_message(notice))
    if theme_list.unsupported_files:
        content = "\n".join([_translate(_UNREAD_FILES), *theme_list.unsupported_files])
        _show_until_closed(window, UNSUPPORTED_FORMAT_TITLE, content)


UNSUPPORTED_FORMAT_TITLE = QT_TRANSLATE_NOOP("BaseInfoBar", "无法读取新版文件")
UNSUPPORTED_FORMAT_CONTENT = QT_TRANSLATE_NOOP(
    "BaseInfoBar", "这个文件是新版 AALC 写的，当前版本读不了，请先升级 AALC。"
)


def show_unsupported_format_error(parent: QWidget) -> None:
    BaseInfoBar.error(
        title=UNSUPPORTED_FORMAT_TITLE,
        content=UNSUPPORTED_FORMAT_CONTENT,
        orient=Qt.Orientation.Horizontal,
        isClosable=True,
        position=InfoBarPosition.TOP,
        duration=5000,
        parent=parent,
    )
