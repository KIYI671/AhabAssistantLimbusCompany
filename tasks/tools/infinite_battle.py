from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QVBoxLayout, QWidget
from qfluentwidgets import BodyLabel, CheckBox, PrimaryPushButton, StrongBodyLabel, TextEdit, qconfig

from app.common.theme import Spacing
from module.automation import auto
from module.config import cfg
from module.game_and_screen import screen
from module.hotkey_listener import ExactGlobalHotKeys
from module.logger import log
from tasks.battle.battle import Battle
from tasks.tools.ui_style import apply_tool_window_theme
from utils.path_manager import path_manager


class BattleWorker(QThread):
    """战斗逻辑工作线程，避免阻塞UI"""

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
        self.defense = defense
        self.defense_on_turn1 = defense_on_turn1
        self.choice_event_handling = choice_event_handling
        self.initialized = False
        self.battle = Battle(is_tool=True)  # 复用镜牢战斗逻辑
        self.background_click = cfg.background_click

    def stop(self):
        """停止工作线程"""
        self.battle.running = False
        if self.background_click is False:
            cfg.set_value("background_click", False)

    def run(self):
        """工作线程的主循环"""
        # 首先进行游戏初始化
        if not self.initialized:
            try:
                from tasks.base.script_task_scheme import init_game

                init_game()
                self._set_win()
                path_manager.initialize_paths(reset_eliminations=False)
                auto.clear_img_cache()
                log.debug(f"初始化图片路径: {path_manager.pic_path}")
                self.initialized = True
                self.initialization_complete.emit()
            except Exception as e:
                self.error_occurred.emit(f"游戏初始化错误: {str(e)}")
                self.msleep(2000)
                return
        self.battle.fight(
            infinite_battle=True,
            defense_on_turn1=self.defense_on_turn1,
            defense_all_time=self.defense,
            choice_event_handling=self.choice_event_handling,
        )

    def _set_win(self):
        try:
            from module.game_and_screen import screen

            if not self.background_click:
                cfg.set_value("background_click", True)
            screen.set_win()
        except Exception as e:
            self.error_occurred.emit(f"窗口设置错误: {str(e)}")


class InfiniteBattles(QWidget):
    def __init__(self):
        """初始化 InfiniteBattles 类的实例。"""
        super().__init__()

        self.worker = None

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
        self.setGeometry(100, 100, 600, 400)  # ui-size: 工具窗口默认位置和大小
        self.setWindowIcon(QIcon("./assets/logo/my_icon_256X256.ico"))

        # 创建布局
        layout = QVBoxLayout()
        layout.setContentsMargins(Spacing.XL, Spacing.XL, Spacing.XL, Spacing.XL)
        layout.setSpacing(Spacing.L)
        hotkey = cfg.shutdown_hotkey

        if cfg.language_in_program == "zh_cn":
            instruction_text = f'你来到了"都市"，这里是不战斗就无法生存的修罗场\n幸好你得到了亚哈神力的相助\n"亚哈降神附身代打"获得了\n使用 {hotkey} 停止战斗'
        else:
            instruction_text = f"You have arrived at the 'The City', a crucible where survival is impossible without combat.\nFortunately, you have gained the aid of Ahab's divine power.\nEmpowered by Ahab's possession, she will fight for you.\nUse {hotkey} to stop the battle."

        self.instruction_label = BodyLabel(instruction_text)
        self.instruction_label.setWordWrap(True)
        layout.addWidget(self.instruction_label)

        # 添加状态显示标签
        self.status_label = StrongBodyLabel("状态：初始化中...")
        self._apply_theme_style()
        qconfig.themeChanged.connect(self._apply_theme_style)
        layout.addWidget(self.status_label)

        # 添加控制按钮
        button_layout = QVBoxLayout()
        button_layout.setSpacing(Spacing.S)

        self.start_stop_button = PrimaryPushButton(self.tr("开始战斗"))
        self.start_stop_button.clicked.connect(self.toggle_battle)
        self.defense_box = CheckBox(self.tr("无限守备"))
        self.defense_on_turn1_box = CheckBox(self.tr("第一回合开启守备"))
        self.not_choose_event_box = CheckBox(self.tr("不处理事件"))
        button_layout.addWidget(self.start_stop_button)
        button_layout.addWidget(self.defense_box)
        button_layout.addWidget(self.defense_on_turn1_box)
        button_layout.addWidget(self.not_choose_event_box)

        layout.addLayout(button_layout)

        # 添加日志显示
        self.log_text = TextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.append("=== 自动战斗日志 ===")
        layout.addWidget(self.log_text)

        self.setLayout(layout)

    def _apply_theme_style(self):
        apply_tool_window_theme(self, "InfiniteBattles")

    def start_battle(self):
        """启动战斗工作线程"""
        if self.worker is None or not self.worker.isRunning():
            self.worker = BattleWorker(
                defense=self.defense_box.isChecked(),
                defense_on_turn1=self.defense_on_turn1_box.isChecked(),
                choice_event_handling=not self.not_choose_event_box.isChecked(),
            )
            self.worker.finished.connect(self.on_battle_finished)
            self.worker.battle_executed.connect(self.on_battle_executed)
            self.worker.error_occurred.connect(self.on_error_occurred)
            self.worker.initialization_complete.connect(self.on_initialization_complete)
            self.worker.start()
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

    def on_battle_finished(self):
        self.log_text.append("战斗线程已停止")
        self.start_stop_button.setText("开始战斗")
        self.status_label.setText("状态：已停止")

    def stop_battle(self):
        """停止战斗工作线程"""
        if self.worker.isRunning():
            self.log_text.append("中止：等待战斗线程停止...")
            if self.worker.background_click is False:
                cfg.set_value("background_click", False)
            self.worker.stop()
            self.worker.wait(1000)  # 等待1秒
            if self.worker.isRunning():
                self.worker.terminate()
                self.worker.wait(1000)
                auto.reset_safety_locks()
            self.defense_box.setDisabled(False)
            self.defense_on_turn1_box.setDisabled(False)
            self.not_choose_event_box.setDisabled(False)
            screen.reset_win()
            auto.clear_img_cache()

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
        if hasattr(self, "worker") and self.worker:
            self.worker.stop()
            self.worker.wait(3000)  # 等待最多3秒
            if self.worker.isRunning():
                self.worker.terminate()
                auto.reset_safety_locks()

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
