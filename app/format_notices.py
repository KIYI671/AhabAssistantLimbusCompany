"""配置和文件格式相关的界面提示。"""

from PySide6.QtCore import QT_TRANSLATE_NOOP, Qt
from PySide6.QtWidgets import QWidget
from qfluentwidgets import InfoBarPosition

from app.card.messagebox_custom import BaseInfoBar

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
