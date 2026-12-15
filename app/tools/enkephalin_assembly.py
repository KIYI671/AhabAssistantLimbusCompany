from datetime import datetime, timedelta

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QLabel,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import CheckBox, InfoBar, InfoBarPosition, qconfig

from app.tools.ui_style import apply_tool_window_theme, get_status_label_style
from module.automation import auto
from module.config import cfg
from module.game_and_screen import screen
from module.logger import log
from module.system.game_control_lock import (
    GameControlLock,
    acquire_game_control_lock_for_config,
)
from tasks.tools.enkephalin_assembly import ProductionRunner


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

        self.worker = None
        self._game_lock_path = None
        self._active_lock_lease: tuple[object, GameControlLock] | None = None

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

        if cfg.language_in_program == "zh_cn":
            instruction_text = "在T巢，大家都知道有更多的时间才能够挣到更多的时间\n\n榨取每一分利润、防止任何浪费是每一个资本家的拿手好戏\n\n来试试这款全新的自动节约小助手吧，为你攫取每一分属于你的利益\n\n（本广告五毛一条，记得删括号内的内容）"
        else:
            instruction_text = "At T-Nest, everyone knows that more time is the only way to earn more time\n\nSqueezing every penny of profit and preventing any waste is the specialty of every capitalist\n\nTry this new automatic savings assistant to grab every penny of your own interests\n\n(This ad is five cents. Remember to delete the content in brackets)"

        self.instruction_label = QLabel(instruction_text)
        self.instruction_label.setWordWrap(True)
        layout.addWidget(self.instruction_label)

        # 添加状态显示标签
        self.status_label = QLabel("状态：初始化中...")
        self._apply_theme_style()
        qconfig.themeChanged.connect(self._apply_theme_style)
        layout.addWidget(self.status_label)

        # 添加控制按钮
        button_layout = QVBoxLayout()

        self.start_msg = self.tr("开始任务")
        self.start_stop_button = QPushButton(self.start_msg)
        self.start_stop_button.clicked.connect(self.toggle_production)
        self.box_msg = self.tr("等待期间关闭游戏")
        self.kill_game_box = CheckBox(self.box_msg)
        button_layout.addWidget(self.start_stop_button)
        button_layout.addWidget(self.kill_game_box)

        button_layout.setAlignment(Qt.AlignCenter)

        layout.addLayout(button_layout)

        # 添加日志显示
        self.log_text = QTextEdit()
        self.log_text.setMaximumHeight(150)
        self.log_text.setReadOnly(True)
        self.log_text.append("=== 自动工作日志 ===")
        layout.addWidget(self.log_text)

        self.setLayout(layout)

    def _apply_theme_style(self):
        apply_tool_window_theme(self, "ProductionModule")
        self.status_label.setStyleSheet(get_status_label_style())

    def _release_lease_for(self, worker: object) -> None:
        if self._active_lock_lease is not None and self._active_lock_lease[0] is worker:
            _, lease = self._active_lock_lease
            self._active_lock_lease = None
            lease.release()

    def start_production(self):
        """启动生产工作线程"""
        if self.worker is None or not self.worker.isRunning():
            try:
                lease = acquire_game_control_lock_for_config(cfg, lock_path=self._game_lock_path)
            except OSError as exc:
                log.error(f"无法启动自动换饼，访问锁文件失败: {exc}")
                self.status_label.setText(self.tr("状态：无法访问运行锁文件"))
                self.log_text.append(self.tr("无法启动：无法访问运行锁文件"))
                InfoBar.warning(
                    title=self.tr("无法启动"),
                    content=self.tr("无法访问运行锁文件，请检查本地应用数据目录权限"),
                    orient=Qt.Orientation.Horizontal,
                    isClosable=True,
                    duration=4000,
                    position=InfoBarPosition.TOP_RIGHT,
                    parent=self,
                )
                return
            if lease is None:
                log.warning("无法启动自动换饼：已有任务正在操作游戏")
                self.status_label.setText(self.tr("状态：已有任务正在操作游戏"))
                self.log_text.append(self.tr("无法启动：已有任务正在操作游戏"))
                InfoBar.warning(
                    title=self.tr("无法启动"),
                    content=self.tr("已有任务正在操作游戏，请等待其结束后再试"),
                    orient=Qt.Orientation.Horizontal,
                    isClosable=True,
                    duration=4000,
                    position=InfoBarPosition.TOP_RIGHT,
                    parent=self,
                )
                return
            try:
                worker = ProductionWork(self.kill_game_box.isChecked())
                self.worker = worker
                self._active_lock_lease = (worker, lease)
                worker.finished.connect(lambda w=worker, lk=lease: self.on_production_finished(w, lk))
                worker.production_executed.connect(self.on_production_executed)
                worker.error_occurred.connect(self.on_error_occurred)
                worker.initialization_complete.connect(self.on_initialization_complete)
                worker.on_waiting_occurred.connect(self.on_waiting_occurred)
                worker.start()
            except Exception:
                lease.release()
                if self._active_lock_lease is not None and self._active_lock_lease[1] is lease:
                    self._active_lock_lease = None
                self.worker = None
                raise
            stop_msg = self.tr("中止工作")
            self.start_stop_button.setText(stop_msg)
            self.log_text.append("正在初始化游戏...")
            self.status_label.setText("状态：初始化中...")
            self.kill_game_box.setDisabled(True)

    def on_initialization_complete(self):
        """当初始化完成时调用"""
        self.log_text.append("游戏初始化完成，开始工作")
        self.status_label.setText("状态：工作中...")

    def on_production_finished(self, worker=None, lease: GameControlLock | None = None):
        if lease is not None:
            lease.release()
        if worker is not None and self._active_lock_lease is not None and self._active_lock_lease[0] is worker:
            self._active_lock_lease = None
        if worker is not None and self.worker is not worker:
            return
        self.log_text.append("工作线程已停止")
        self.start_stop_button.setText(self.start_msg)
        self.status_label.setText("状态：已停止")

    def stop_production(self):
        """停止工作工作线程"""
        worker = self.worker
        if worker is not None and worker.isRunning():
            self.log_text.append("中止：等待工作线程停止...")
            worker.stop()
            worker.wait(1000)  # 等待1秒
            if worker.isRunning():
                worker.terminate()
                worker.wait(1000)
            self.kill_game_box.setDisabled(False)
            if cfg.set_reduce_miscontact and not cfg.simulator:
                screen.reset_win()
            auto.clear_img_cache()
        if worker is not None and not worker.isRunning():
            self._release_lease_for(worker)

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
        # 停止工作线程
        worker = getattr(self, "worker", None)
        if worker:
            worker.stop()
            worker.wait(3000)  # 等待最多3秒
            if worker.isRunning():
                worker.terminate()
                worker.wait(1000)
            if not worker.isRunning():
                self._release_lease_for(worker)

        # 资源清理
        if self.worker is not None and self.worker.isRunning():
            try:
                if cfg.set_reduce_miscontact and not cfg.simulator:
                    screen.reset_win()
                auto.clear_img_cache()
            except Exception as e:
                log.error(f"关闭自动换饼窗口时清理失败: {e}")
        event.accept()
