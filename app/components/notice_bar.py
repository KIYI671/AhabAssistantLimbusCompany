# coding: utf-8
"""分身专用轻量提示条。

三月七的 NoticeBar 依赖其专属组件库；这里用 Qt 原生控件提供
setIcon/setContent/show/hide 同名接口，让凭据对话框无需改动调用点。
"""
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy
from qfluentwidgets import FluentIcon as FIF


class NoticeBar(QFrame):
    def __init__(self, parent=None, closable=False):
        super().__init__(parent)
        self.setObjectName("twinNoticeBar")
        self.setStyleSheet(
            "QFrame#twinNoticeBar { background: rgba(0,0,0,0.06); border-radius: 6px; }"
        )
        layout = QHBoxLayout(self)
        layout.setContentsMargins(10, 6, 10, 6)
        layout.setSpacing(8)
        self._icon = QLabel(self)
        self._icon.setFixedSize(16, 16)
        self._content = QLabel(self)
        self._content.setWordWrap(True)
        self._content.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        layout.addWidget(self._icon)
        layout.addWidget(self._content, 1)
        self.setIcon(FIF.INFO)
        self.hide()

    def setIcon(self, icon):
        try:
            pixmap = icon.icon().pixmap(16, 16)
            self._icon.setPixmap(pixmap)
        except Exception:
            self._icon.clear()

    def setContent(self, text):
        self._content.setText(str(text))

    def addWidget(self, widget):
        self.layout().addWidget(widget)
