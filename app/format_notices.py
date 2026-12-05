"""配置和文件格式相关的界面提示。"""

from PySide6.QtCore import QT_TRANSLATE_NOOP, Qt
from PySide6.QtWidgets import QWidget
from qfluentwidgets import InfoBarPosition

from app.card.messagebox_custom import BaseInfoBar


def show_unsupported_format_error(parent: QWidget) -> None:
    BaseInfoBar.error(
        title=QT_TRANSLATE_NOOP("BaseInfoBar", "无法读取新版文件"),
        content=QT_TRANSLATE_NOOP("BaseInfoBar", "这个文件是新版 AALC 写的，当前版本读不了，请先升级 AALC。"),
        orient=Qt.Orientation.Horizontal,
        isClosable=True,
        position=InfoBarPosition.TOP,
        duration=5000,
        parent=parent,
    )
