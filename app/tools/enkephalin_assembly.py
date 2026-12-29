from datetime import datetime, timedelta

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QVBoxLayout, QWidget
from qfluentwidgets import CheckBox, PrimaryPushButton, TextEdit, qconfig

from app.common.theme import Spacing
from app.tools.ui_style import add_tool_header, apply_tool_window_theme
from app.workers.game_lock_runner import GameLockRunner
from module.automation import auto
from module.config import cfg
from module.game_and_screen import screen
from module.logger import log
from tasks.tools.enkephalin_assembly import ProductionRunner


def _cleanup_production_session() -> None:
    if cfg.set_reduce_miscontact and not cfg.simulator:
        screen.reset_win()
    auto.clear_img_cache()


class ProductionWork(QThread):
    """自动换饼 Qt 信号桥。"""

    production_executed = Signal()
    error_occurred = Signal(str)
    initialization_complete = Signal()
    on_waiting_occurred = Signal(int, int, int)

    def __init__(self, kill_game=False, parent=None):
        super().__init__(parent)
        self._runner = ProductionRunner(kill_game_enabled=kill_game)

    def stop(self):
        self._runner.stop()

    def run(self):
        self._runner.run(
            on_initialized=self.initialization_complete.emit,
            on_error=self.error_occurred.emit,
            on_waiting=self.on_waiting_occurred.emit,
        )


class ProductionModule(QWidget):
    def __init__(self):
        """初始化 ProductionModule 类的实例。"""
        super().__init__()

        self._game_run = GameLockRunner(self)

        # 关闭时删除自身，不影响其他窗口/应用
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setup_ui()

    def setup_ui(self):
        """配置窗口的基本属性和界面元素。"""
        self.setWindowTitle("自动换饼")
        self.setGeometry(100, 100, 600, 400)
        self.setWindowIcon(QIcon("./assets/logo/my_icon_256X256.ico"))

        # 创建布局
        layout = QVBoxLayout()
        layout.setContentsMargins(Spacing.XL, Spacing.XL, Spacing.XL, Spacing.XL)
        layout.setSpacing(Spacing.L)

        if cfg.language_in_program == "zh_cn":
            instruction_text = "在T巢，大家都知道有更多的时间才能够挣到更多的时间\n榨取每一分利润、防止任何浪费是每一个资本家的拿手好戏\n来试试这款全新的自动节约小助手吧，为你攫取每一分属于你的利益\n（本广告五毛一条，记得删括号内的内容）"
        else:
            instruction_text = "At T-Nest, everyone knows that more time is the only way to earn more time\nSqueezing every penny of profit and preventing any waste is the specialty of every capitalist\nTry this new automatic savings assistant to grab every penny of your own interests\n(This ad is five cents. Remember to delete the content in brackets)"

        self.instruction_label, self.status_label = add_tool_header(layout, instruction_text.splitlines())
        self._apply_theme_style()
        qconfig.themeChanged.connect(self._apply_theme_style)

        # 添加控制按钮
        button_layout = QVBoxLayout()
        button_layout.setSpacing(Spacing.S)

        self.start_msg = self.tr("开始任务")
        self.start_stop_button = PrimaryPushButton(self.start_msg)
        self.start_stop_button.clicked.connect(self.toggle_production)
        self.box_msg = self.tr("等待期间关闭游戏")
        self.kill_game_box = CheckBox(self.box_msg)
        button_layout.addWidget(self.start_stop_button)
        button_layout.addWidget(self.kill_game_box)

        layout.addLayout(button_layout)

        # 添加日志显示
        self.log_text = TextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.append("=== 自动工作日志 ===")
        layout.addWidget(self.log_text)

        self.setLayout(layout)

    def _apply_theme_style(self):
        apply_tool_window_theme(self, "ProductionModule")

    @property
    def worker(self):
        return self._game_run.worker

    def _on_lock_denied(self, reason: str) -> None:
        self.status_label.setText(reason)
        self.log_text.append(reason)

    def start_production(self):
        """启动生产工作线程"""
        if self._game_run.is_running():
            return
        with self._game_run.acquire(title=self.tr("无法启动"), on_denied=self._on_lock_denied) as ticket:
            if ticket is None:
                return
            worker = ProductionWork(self.kill_game_box.isChecked())
            worker.production_executed.connect(self.on_production_executed)
            worker.error_occurred.connect(self.on_error_occurred)
            worker.initialization_complete.connect(self.on_initialization_complete)
            worker.on_waiting_occurred.connect(self.on_waiting_occurred)
            ticket.start(worker, on_finished=self.on_production_finished)
            stop_msg = self.tr("中止工作")
            self.start_stop_button.setText(stop_msg)
            self.log_text.append("正在初始化游戏...")
            self.status_label.setText("状态：初始化中...")
            self.kill_game_box.setDisabled(True)

    def on_initialization_complete(self):
        """当初始化完成时调用"""
        self.log_text.append("游戏初始化完成，开始工作")
        self.status_label.setText("状态：工作中...")

    def on_production_finished(self):
        self.log_text.append("工作线程已停止")
        self.start_stop_button.setText(self.start_msg)
        self.status_label.setText("状态：已停止")
        self.kill_game_box.setDisabled(False)

    def stop_production(self):
        """停止工作工作线程"""
        worker = self.worker
        was_running = worker is not None and worker.isRunning()
        if was_running:
            self.log_text.append("中止：等待工作线程停止...")
        self._game_run.stop(
            request_stop=worker.stop if was_running else None,
            grace_ms=1000,
            terminate_ms=1000,
            cleanup=_cleanup_production_session if was_running else None,
        )
        if was_running:
            self.kill_game_box.setDisabled(False)

    def toggle_production(self):
        """切换生产状态"""
        if self.worker is None or not self.worker.isRunning():
            self.start_production()
        else:
            self.stop_production()

    def on_production_executed(self):
        """当执行生产时调用"""
        self.status_label.setText("状态：正在生产...")
        # 避免日志过多，只偶尔记录
        import time

        current_time = int(time.time())
        if not hasattr(self, "_last_log_time") or current_time - self._last_log_time > 10:
            self.log_text.append("生产操作执行")
            self._last_log_time = current_time

    def on_error_occurred(self, error_msg):
        """当发生错误时调用"""
        self.status_label.setText(f"状态：错误 - {error_msg[:50]}...")
        self.log_text.append(f"错误: {error_msg}")
        log.error(f"生产错误: {error_msg}")

    def on_waiting_occurred(self, current_enk, next_time, waiting_time):
        """当发生等待时调用"""
        now_time = datetime.now()
        self.log_text.append(f"当前时间: {now_time.strftime('%Y-%m-%d %H:%M:%S')}")
        self.log_text.append(f"当前体力: {current_enk}")
        self.log_text.append(f"状态：等待 - 下一次体力回复时间: {next_time} s")
        self.log_text.append(f"等待: 下一次执行模块生产等待时间: {waiting_time} s")
        future_time = now_time + timedelta(seconds=waiting_time)
        self.log_text.append(f"预计下一次操作时间: {future_time.strftime('%Y-%m-%d %H:%M:%S')}")
        log.info(f"生产等待: 下一次体力回复时间: {next_time} s，下一次执行模块生产等待时间: {waiting_time} s")

    def closeEvent(self, event):
        """窗口关闭时停止所有定时器和工作线程"""
        worker = self.worker
        was_running = worker is not None and worker.isRunning()
        self._game_run.stop(
            request_stop=worker.stop if was_running else None,
            grace_ms=3000,
            terminate_ms=1000,
            cleanup=_cleanup_production_session if was_running else None,
        )
        event.accept()
