from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import QLabel, QPushButton, QVBoxLayout, QWidget
from qfluentwidgets import InfoBar, InfoBarPosition

from app.tools.ui_style import apply_tool_window_theme
from module.config import cfg
from module.logger import log
from module.system.game_control_lock import GameControlLock, acquire_game_control_lock_for_config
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
        self._game_lock_path = None
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle("图式构筑")
        self.status = QLabel("击败第一层首领后结算并自动重开。前台模式需保持游戏在前台。")
        self.status.setWordWrap(True)
        self.button = QPushButton("开始")
        self.button.clicked.connect(self.toggle_run)
        layout = QVBoxLayout(self)
        layout.addWidget(self.status)
        layout.addWidget(self.button)
        self.resize(380, 120)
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
        try:
            lease = acquire_game_control_lock_for_config(cfg, lock_path=self._game_lock_path)
        except OSError as exc:
            log.error(f"无法启动图式构筑，访问锁文件失败: {exc}")
            self.status.setText("无法访问运行锁文件，请检查本地应用数据目录权限。")
            InfoBar.warning(
                title="无法启动",
                content="无法访问运行锁文件，请检查本地应用数据目录权限",
                orient=Qt.Orientation.Horizontal,
                isClosable=True,
                duration=4000,
                position=InfoBarPosition.TOP_RIGHT,
                parent=self,
            )
            return
        if lease is None:
            log.warning("无法启动图式构筑：已有任务正在操作游戏")
            self.status.setText("已有任务正在操作游戏，请等待其结束后再试。")
            InfoBar.warning(
                title="无法启动",
                content="已有任务正在操作游戏，请等待其结束后再试",
                orient=Qt.Orientation.Horizontal,
                isClosable=True,
                duration=4000,
                position=InfoBarPosition.TOP_RIGHT,
                parent=self,
            )
            return
        try:
            worker = SchemacraftRun(self)
            self.worker = worker
            worker.status.connect(self.status.setText)
            worker.finished.connect(lambda w=worker, lk=lease: self.on_finished(w, lk))
            self.button.setText("停止")
            worker.start()
        except Exception:
            lease.release()
            self.worker = None
            raise

    def on_finished(self, worker=None, lease: GameControlLock | None = None):
        if lease is not None:
            lease.release()
        if worker is not None and self.worker is not worker:
            return
        if self.worker is not None:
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
