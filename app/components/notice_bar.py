# coding: utf-8
"""分身专用轻量提示条。

三月七的 NoticeBar 依赖其专属组件库；这里用 Qt 原生控件提供
setIcon/setContent/show/hide 同名接口，让凭据对话框无需改动调用点。
"""
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy
from qfluentwidgets import FluentIcon as FIF
from qfluentwidgets import qconfig

from app.common.theme import render_qss


class NoticeBar(QFrame):
    def __init__(self, parent=None, closable=False):
        super().__init__(parent)
        self.setObjectName("twinNoticeBar")
        self._apply_theme_styles()
        qconfig.themeChanged.connect(self._apply_theme_styles)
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

    def _apply_theme_styles(self):
        self.setStyleSheet(render_qss(
            "QFrame#twinNoticeBar { background: $fill_subtle; border-radius: 6px; }"
        ))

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
