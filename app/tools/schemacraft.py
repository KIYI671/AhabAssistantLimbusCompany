from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget
from qfluentwidgets import BodyLabel, PrimaryPushButton, qconfig

from app.common.theme import Spacing
from app.tools.ui_style import apply_tool_window_theme
from tasks.tools.schemacraft import SchemacraftRunner


class SchemacraftRun(QThread):
    """图式构筑后台 Qt 信号桥。"""

    status = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._runner = SchemacraftRunner(on_status=self.status.emit)
        self.stop_requested = self._runner.stop_requested

    def run(self):
        self._runner.run()


class SchemacraftTool(QWidget):
    def __init__(self):
        super().__init__()
        self.worker = None
        self.can_start = None
        self.closing = False
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle("图式构筑")
        self.status = BodyLabel("击败第一层首领后结算并自动重开。前台模式需保持游戏在前台。")
        self.status.setWordWrap(True)
        self.button = PrimaryPushButton("开始")
        self.button.clicked.connect(self.toggle_run)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(Spacing.XL, Spacing.XL, Spacing.XL, Spacing.XL)
        layout.setSpacing(Spacing.L)
        layout.addWidget(self.status)
        layout.addWidget(self.button)
        self.resize(380, 160)
        self._apply_theme_style()
        qconfig.themeChanged.connect(self._apply_theme_style)

    def _apply_theme_style(self):
        apply_tool_window_theme(self, "SchemacraftTool")

    def is_running(self):
        return self.worker is not None and self.worker.isRunning()

    def toggle_run(self):
        if self.worker is not None:
            self.worker.stop_requested.set()
            self.button.setEnabled(False)
            return
        if self.can_start is not None and not self.can_start():
            self.status.setText("请先停止主任务并关闭其他小工具。")
            return
        self.worker = SchemacraftRun(self)
        self.worker.status.connect(self.status.setText)
        self.worker.finished.connect(self.on_finished)
        self.button.setText("停止")
        self.worker.start()

    def on_finished(self):
        self.worker.deleteLater()
        self.worker = None
        if self.closing:
            self.close()
            return
        self.button.setText("开始")
        self.button.setEnabled(True)

    def closeEvent(self, event):
        if self.is_running():
            self.closing = True
            self.worker.stop_requested.set()
            event.ignore()
            return
        super().closeEvent(event)
