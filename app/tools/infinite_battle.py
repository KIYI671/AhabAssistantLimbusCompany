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
from module.hotkey_listener import ExactGlobalHotKeys
from module.logger import log
from module.system.game_control_lock import (
    GameControlLock,
    acquire_game_control_lock_for_config,
)
from tasks.tools.infinite_battle import InfiniteBattleRunner


class BattleWorker(QThread):
    """战斗逻辑 Qt 信号桥。"""

    battle_executed = Signal()
    error_occurred = Signal(str)
    initialization_complete = Signal()

    def __init__(
        self,
        defense=False,
        defense_on_turn1=False,
        choice_event_handling=True,
        parent=None,
    ):
        super().__init__(parent)
        self._runner = InfiniteBattleRunner(
            defense=defense,
            defense_on_turn1=defense_on_turn1,
            choice_event_handling=choice_event_handling,
        )

    @property
    def background_click(self):
        return self._runner.background_click

    def stop(self):
        self._runner.stop()

    def run(self):
        self._runner.run(
            on_initialized=self.initialization_complete.emit,
            on_error=self.error_occurred.emit,
        )


class InfiniteBattles(QWidget):
    def __init__(self):
        """初始化 InfiniteBattles 类的实例。"""
        super().__init__()

        self.worker = None
        self._game_lock_path = None
        self._active_lock_lease: tuple[object, GameControlLock] | None = None

        # 关闭时删除自身，不影响其他窗口/应用
        self.setAttribute(Qt.WA_DeleteOnClose, True)
        self.setup_ui()

        # 启动快捷键监听
        try:
            self.listener = ExactGlobalHotKeys(
                {
                    cfg.shutdown_hotkey: self._on_stop_shortcut,
                }
            )
        except ValueError:
            log.error("快捷键监听启动失败，请确认设置的快捷键格式有效")
            self.listener = None

        if self.listener:
            self.listener.start()

    def setup_ui(self):
        """配置窗口的基本属性和界面元素。"""
        self.setWindowTitle("自动战斗")
        self.setGeometry(100, 100, 600, 400)
        self.setWindowIcon(QIcon("./assets/logo/my_icon_256X256.ico"))

        # 创建布局
        layout = QVBoxLayout()
        hotkey = cfg.shutdown_hotkey

        if cfg.language_in_program == "zh_cn":
            instruction_text = f'你来到了"都市"，这里是不战斗就无法生存的修罗场\n\n幸好你得到了亚哈神力的相助\n\n"亚哈降神附身代打"获得了\n\n使用 {hotkey} 停止战斗'
        else:
            instruction_text = f"You have arrived at the 'The City', a crucible where survival is impossible without combat.\n\nFortunately, you have gained the aid of Ahab's divine power.\n\nEmpowered by Ahab's possession, she will fight for you.\n\nUse {hotkey} to stop the battle."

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

        self.start_stop_button = QPushButton(self.tr("开始战斗"))
        self.start_stop_button.clicked.connect(self.toggle_battle)
        self.defense_box = CheckBox(self.tr("无限守备"))
        self.defense_on_turn1_box = CheckBox(self.tr("第一回合开启守备"))
        self.not_choose_event_box = CheckBox(self.tr("不处理事件"))
        button_layout.addWidget(self.start_stop_button)
        button_layout.addWidget(self.defense_box)
        button_layout.addWidget(self.defense_on_turn1_box)
        button_layout.addWidget(self.not_choose_event_box)

        button_layout.setAlignment(Qt.AlignCenter)

        layout.addLayout(button_layout)

        # 添加日志显示
        self.log_text = QTextEdit()
        self.log_text.setMaximumHeight(150)
        self.log_text.setReadOnly(True)
        self.log_text.append("=== 自动战斗日志 ===")
        layout.addWidget(self.log_text)

        self.setLayout(layout)

    def _apply_theme_style(self):
        apply_tool_window_theme(self, "InfiniteBattles")
        self.status_label.setStyleSheet(get_status_label_style())

    def _release_lease_for(self, worker: object) -> None:
        if self._active_lock_lease is not None and self._active_lock_lease[0] is worker:
            _, lease = self._active_lock_lease
            self._active_lock_lease = None
            lease.release()

    def start_battle(self):
        """启动战斗工作线程"""
        if self.worker is None or not self.worker.isRunning():
            try:
                lease = acquire_game_control_lock_for_config(cfg, lock_path=self._game_lock_path)
            except OSError as exc:
                log.error(f"无法启动自动战斗，访问锁文件失败: {exc}")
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
                log.warning("无法启动自动战斗：已有任务正在操作游戏")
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
                worker = BattleWorker(
                    defense=self.defense_box.isChecked(),
                    defense_on_turn1=self.defense_on_turn1_box.isChecked(),
                    choice_event_handling=not self.not_choose_event_box.isChecked(),
                )
                self.worker = worker
                self._active_lock_lease = (worker, lease)
                worker.finished.connect(lambda w=worker, lk=lease: self.on_battle_finished(w, lk))
                worker.battle_executed.connect(self.on_battle_executed)
                worker.error_occurred.connect(self.on_error_occurred)
                worker.initialization_complete.connect(self.on_initialization_complete)
                worker.start()
            except Exception:
                lease.release()
                if self._active_lock_lease is not None and self._active_lock_lease[1] is lease:
                    self._active_lock_lease = None
                self.worker = None
                raise
            self.start_stop_button.setText(self.tr("停止战斗"))
            self.log_text.append("正在初始化游戏...")
            self.status_label.setText("状态：初始化中...")
            self.defense_box.setDisabled(True)
            self.defense_on_turn1_box.setDisabled(True)
            self.not_choose_event_box.setDisabled(True)

    def on_initialization_complete(self):
        """当初始化完成时调用"""
        self.log_text.append("游戏初始化完成，开始战斗")
        self.status_label.setText(self.tr("状态：战斗中..."))

    def on_battle_finished(self, worker=None, lease: GameControlLock | None = None):
        if lease is not None:
            lease.release()
        if worker is not None and self._active_lock_lease is not None and self._active_lock_lease[0] is worker:
            self._active_lock_lease = None
        if worker is not None and self.worker is not worker:
            return
        self.log_text.append("战斗线程已停止")
        self.start_stop_button.setText("开始战斗")
        self.status_label.setText("状态：已停止")

    def stop_battle(self):
        """停止战斗工作线程"""
        worker = self.worker
        if worker is not None and worker.isRunning():
            self.log_text.append("中止：等待战斗线程停止...")
            if worker.background_click is False:
                cfg.set_value("background_click", False)
            worker.stop()
            worker.wait(1000)  # 等待1秒
            if worker.isRunning():
                worker.terminate()
                worker.wait(1000)
                auto.reset_safety_locks()
            self.defense_box.setDisabled(False)
            self.defense_on_turn1_box.setDisabled(False)
            self.not_choose_event_box.setDisabled(False)
            screen.reset_win()
            auto.clear_img_cache()
        if worker is not None and not worker.isRunning():
            self._release_lease_for(worker)

    def toggle_battle(self):
        """切换战斗状态"""
        if self.worker is None or not self.worker.isRunning():
            self.start_battle()
        else:
            self.stop_battle()

    def on_battle_executed(self):
        """当执行战斗时调用"""
        self.status_label.setText(self.tr("状态：正在战斗..."))
        # 避免日志过多，只偶尔记录
        import time

        current_time = int(time.time())
        if not hasattr(self, "_last_log_time") or current_time - self._last_log_time > 10:
            self.log_text.append(self.tr("战斗操作执行"))
            self._last_log_time = current_time

    def on_error_occurred(self, error_msg):
        """当发生错误时调用"""
        self.status_label.setText(f"状态：错误 - {error_msg[:50]}...")
        self.log_text.append(f"错误: {error_msg}")
        log.error(f"战斗错误: {error_msg}")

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
                auto.reset_safety_locks()
            if not worker.isRunning():
                self._release_lease_for(worker)

        # 资源清理
        try:
            if self.worker is not None and self.worker.isRunning():
                screen.reset_win()
                auto.clear_img_cache()
                self.listener.stop()
        except Exception:
            # 忽略清理异常，避免影响关闭
            pass
        event.accept()

    def _on_stop_shortcut(self):
        """快捷键停止战斗"""
        if self.worker and self.worker.isRunning():
            self.stop_battle()
