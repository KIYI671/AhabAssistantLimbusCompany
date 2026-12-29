from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import QVBoxLayout, QWidget
from qfluentwidgets import BodyLabel, PrimaryPushButton, qconfig

from app.common.theme import Spacing
from app.tools.ui_style import apply_tool_window_theme
from app.workers.game_lock_runner import GameLockRunner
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
        self._game_run = GameLockRunner(self)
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

    @property
    def worker(self):
        return self._game_run.worker

    def is_running(self):
        return self._game_run.is_running()

    def toggle_run(self):
        if self.worker is not None:
            self.worker.stop_requested.set()
            self.button.setEnabled(False)
            return
        if self.can_start is not None and not self.can_start():
            self.status.setText("请先停止主任务并关闭其他小工具。")
            return
        with self._game_run.acquire(title=self.tr("无法启动"), on_denied=self.status.setText) as ticket:
            if ticket is None:
                return
            # 不挂窗口 parent 且把 deleteLater 放在 start() 之后，避免关窗瞬间先销毁线程对象导致漏放锁。
            worker = SchemacraftRun()
            worker.status.connect(self.status.setText)
            self.button.setText("停止")
            try:
                ticket.start(worker, on_finished=self._on_finished)
            except Exception:
                self.button.setText("开始")
                self.button.setEnabled(True)
                raise
            worker.finished.connect(worker.deleteLater)

    def _on_finished(self):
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
