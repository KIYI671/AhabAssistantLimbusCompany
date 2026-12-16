import sys
from typing import Callable

from PySide6.QtCore import QT_TRANSLATE_NOOP, Qt
from PySide6.QtGui import QFont, QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QHBoxLayout,
    QStackedLayout,
    QStackedWidget,
    QStyle,
    QStyleOptionButton,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CheckBox,
    ComboBox,
    FluentIcon,
    FlyoutViewBase,
    HorizontalSeparator,
    IconWidget,
    InfoBar,
    InfoBarPosition,
    LineEdit,
    PlainTextEdit,
    PopUpAniStackedWidget,
    PrimaryPushButton,
    PushButton,
    StrongBodyLabel,
    Theme,
    ToolTipFilter,
    ToolTipPosition,
    TransparentPushButton,
    TransparentToolButton,
    setCustomStyleSheet,
    setFont,
)

from app import mediator, page_name_and_index, task_check_box, toggle_button_group
from app.base_combination import (
    TASK_ROW_HEIGHT,
    TASK_ROW_MARGINS,
    CheckBoxWithButton,
    fit_task_row_button,
)
from app.base_tools import (
    BaseCheckBox,
    BaseLabel,
    BaseSettingLayout,
    BaseSpinBox,
    ChangePageButton,
    HoverRow,
    NormalTextButton,
    ToSettingButton,
)
from app.common.icons import LiveColoredIcon
from app.common.log_dispatcher import ui_log_dispatcher
from app.common.theme import FontSize, Spacing, on_accent, render_qss, render_qss_pair, theme_palette
from app.language_manager import LanguageManager
from app.page_card import (
    PageDailyTask,
    PageGetPrize,
    PageLunacyToEnkephalin,
    PageMirror,
    PageSetWindows,
)
from app.team_setting_card import TeamSettingCard
from app.widget.custom_segmented_widget import CustomSegmentedWidget
from app.workers.script_task import create_ui_task_hooks, my_script_task
from module.after_completion_types import (
    ACTION_EXIT_AALC,
    ACTION_EXIT_EMULATOR,
    ACTION_EXIT_GAME,
    POWER_ACTION_HIBERNATE,
    POWER_ACTION_LOCK,
    POWER_ACTION_NONE,
    POWER_ACTION_SHUTDOWN,
    POWER_ACTION_SLEEP,
    normalize_after_completion_config,
)
from module.automation import auto
from module.config import TeamSetting, cfg
from module.game_and_screen import screen
from module.hotkey_listener import ExactGlobalHotKeys
from module.logger import log
from module.start_command import StartRequest
from module.system.game_control_lock import (
    GameControlLock,
    acquire_game_control_lock,
    game_lock_path_for_config,
)
from module.system_actions import (
    autodaily_exit_to_after_completion_config,
    get_after_completion_config,
    set_after_completion_config,
)
from tasks.base.task_hooks import set_task_hooks
from utils.utils import check_hard_mirror_time


class AfterCompletionActionEditor(FlyoutViewBase):
    def __init__(
        self,
        actions: list[str],
        power_action: str,
        on_apply: Callable[[list[str], str, bool], None],
        parent=None,
    ):
        super().__init__(parent)
        self._on_apply = on_apply
        self._action_text = {
            ACTION_EXIT_GAME: QT_TRANSLATE_NOOP("AfterCompletionActionEditor", "退出游戏"),
            ACTION_EXIT_EMULATOR: QT_TRANSLATE_NOOP("AfterCompletionActionEditor", "退出模拟器"),
            ACTION_EXIT_AALC: QT_TRANSLATE_NOOP("AfterCompletionActionEditor", "退出AALC"),
        }
        self._power_items = [
            (QT_TRANSLATE_NOOP("AfterCompletionActionEditor", "无"), POWER_ACTION_NONE),
            (QT_TRANSLATE_NOOP("AfterCompletionActionEditor", "睡眠"), POWER_ACTION_SLEEP),
            (QT_TRANSLATE_NOOP("AfterCompletionActionEditor", "休眠"), POWER_ACTION_HIBERNATE),
            (QT_TRANSLATE_NOOP("AfterCompletionActionEditor", "锁屏"), POWER_ACTION_LOCK),
            (QT_TRANSLATE_NOOP("AfterCompletionActionEditor", "关机"), POWER_ACTION_SHUTDOWN),
        ]
        self._title_actions = QT_TRANSLATE_NOOP("AfterCompletionActionEditor", "前置动作（可多选）")
        self._title_power = QT_TRANSLATE_NOOP("AfterCompletionActionEditor", "最终动作（单选）")
        self._button_apply_once = QT_TRANSLATE_NOOP("AfterCompletionActionEditor", "仅本次生效")
        self._button_save_default = QT_TRANSLATE_NOOP("AfterCompletionActionEditor", "保存为默认")

        self.vbox = QVBoxLayout(self)
        self.vbox.setSpacing(Spacing.S)
        self.vbox.setContentsMargins(Spacing.L, Spacing.M, Spacing.L, Spacing.M)

        self.label_actions = BodyLabel(self._title_actions)
        self.vbox.addWidget(self.label_actions)

        self.box_exit_game = CheckBox(self._action_text[ACTION_EXIT_GAME], self)
        self.box_exit_emulator = CheckBox(self._action_text[ACTION_EXIT_EMULATOR], self)
        self.box_exit_aalc = CheckBox(self._action_text[ACTION_EXIT_AALC], self)
        self.vbox.addWidget(self.box_exit_game)
        self.vbox.addWidget(self.box_exit_emulator)
        self.vbox.addWidget(self.box_exit_aalc)

        # 组内（标题和它的选项、选项之间）间距 S，两组之间多留一个 S
        self.vbox.addSpacing(Spacing.S)
        self.label_power = BodyLabel(self._title_power)
        self.vbox.addWidget(self.label_power)

        self.power_combo = ComboBox(self)
        self.power_combo.addItems([self.tr(text) for text, _ in self._power_items])
        self.vbox.addWidget(self.power_combo)

        # 弹窗比内容高，多出来的高度放在按钮上面；不放的话会分给两个标题，标题和选项之间就空出一大块
        self.vbox.addSpacing(Spacing.S)
        self.vbox.addStretch(1)
        self.button_row = QHBoxLayout()
        self.button_apply = PushButton(self._button_apply_once, self)
        self.button_save = PrimaryPushButton(self._button_save_default, self)
        self.button_row.addWidget(self.button_apply)
        self.button_row.addWidget(self.button_save)
        self.vbox.addLayout(self.button_row)

        self.set_state(actions, power_action)

        self.button_apply.clicked.connect(lambda: self._apply(False))
        self.button_save.clicked.connect(lambda: self._apply(True))
        self.retranslateUi()

    def set_state(self, actions: list[str], power_action: str) -> None:
        self.box_exit_game.setChecked(ACTION_EXIT_GAME in actions)
        self.box_exit_emulator.setChecked(ACTION_EXIT_EMULATOR in actions)
        self.box_exit_aalc.setChecked(ACTION_EXIT_AALC in actions)
        self._set_power_combo(power_action)

    def _set_power_combo(self, power_action: str) -> None:
        for index, (_, value) in enumerate(self._power_items):
            if value == power_action:
                self.power_combo.setCurrentIndex(index)
                return
        self.power_combo.setCurrentIndex(0)

    def _collect_actions(self) -> list[str]:
        actions: list[str] = []
        if self.box_exit_game.isChecked():
            actions.append(ACTION_EXIT_GAME)
        if self.box_exit_emulator.isChecked():
            actions.append(ACTION_EXIT_EMULATOR)
        if self.box_exit_aalc.isChecked():
            actions.append(ACTION_EXIT_AALC)
        return actions

    def _collect_power_action(self) -> str:
        idx = max(0, self.power_combo.currentIndex())
        return self._power_items[idx][1]

    def _apply(self, permanent: bool) -> None:
        self._on_apply(self._collect_actions(), self._collect_power_action(), permanent)

    def retranslateUi(self):
        self.label_actions.setText(self.tr(self._title_actions))
        self.label_power.setText(self.tr(self._title_power))
        self.box_exit_game.setText(self.tr(self._action_text[ACTION_EXIT_GAME]))
        self.box_exit_emulator.setText(self.tr(self._action_text[ACTION_EXIT_EMULATOR]))
        self.box_exit_aalc.setText(self.tr(self._action_text[ACTION_EXIT_AALC]))
        for index, (text, _) in enumerate(self._power_items):
            self.power_combo.setItemText(index, self.tr(text))
        self.button_apply.setText(self.tr(self._button_apply_once))
        self.button_save.setText(self.tr(self._button_save_default))


# qfluentwidgets PlainTextEdit 自带底色（深色主题下是灰块）和 hover/focus 底色变化，只读日志框不需要这些交互态，
# 所以背景设为 transparent 并统一三种状态；focus 的强调色下划线由调用处 layer.hide() 隐藏
_LOG_TEXT_EDIT_QSS = """
    PlainTextEdit, PlainTextEdit:hover, PlainTextEdit:focus {
        color: $text_secondary;
        background-color: transparent;
        border: 1px solid transparent;
        padding: $spacing_m;
    }
"""


class AfterCompletionSelector(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent=parent)
        self._none_text = QT_TRANSLATE_NOOP("AfterCompletionSelector", "无")
        self._action_text = {
            ACTION_EXIT_GAME: QT_TRANSLATE_NOOP("AfterCompletionSelector", "退出游戏"),
            ACTION_EXIT_EMULATOR: QT_TRANSLATE_NOOP("AfterCompletionSelector", "退出模拟器"),
            ACTION_EXIT_AALC: QT_TRANSLATE_NOOP("AfterCompletionSelector", "退出AALC"),
        }
        self._power_text = {
            POWER_ACTION_NONE: QT_TRANSLATE_NOOP("AfterCompletionSelector", "无"),
            POWER_ACTION_SLEEP: QT_TRANSLATE_NOOP("AfterCompletionSelector", "睡眠"),
            POWER_ACTION_HIBERNATE: QT_TRANSLATE_NOOP("AfterCompletionSelector", "休眠"),
            POWER_ACTION_LOCK: QT_TRANSLATE_NOOP("AfterCompletionSelector", "锁屏"),
            POWER_ACTION_SHUTDOWN: QT_TRANSLATE_NOOP("AfterCompletionSelector", "关机"),
        }
        self._edit_button_text = QT_TRANSLATE_NOOP("AfterCompletionSelector", "编辑")
        self._saved_text = QT_TRANSLATE_NOOP("AfterCompletionSelector", "默认")
        self._once_text = QT_TRANSLATE_NOOP("AfterCompletionSelector", "本次")
        self._exit_prefix_text = QT_TRANSLATE_NOOP("AfterCompletionSelector", "退出")
        self._joiner_text = QT_TRANSLATE_NOOP("AfterCompletionSelector", "与")
        self._after_power_text = QT_TRANSLATE_NOOP("AfterCompletionSelector", "后，再{0}")
        self._power_only_text = QT_TRANSLATE_NOOP("AfterCompletionSelector", "执行{0}")
        self._do_nothing_text = QT_TRANSLATE_NOOP("AfterCompletionSelector", "什么也不干")
        self._tool_tip_text = QT_TRANSLATE_NOOP(
            "AfterCompletionSelector", "支持组合动作：退出目标后再执行电源动作，可选择仅本次或保存默认"
        )
        self._queued_text = QT_TRANSLATE_NOOP("AfterCompletionSelector", "存在另一定时任务")
        self._queued_tooltip_text = QT_TRANSLATE_NOOP(
            "AfterCompletionSelector",
            "还有排队中的自动任务，本次任务结束后不会执行收尾动作，待全部任务完成后由最后一个任务执行",
        )

        self.hbox = QHBoxLayout(self)
        self.hbox.setContentsMargins(0, 0, 0, 0)
        self.hbox.setSpacing(Spacing.S)

        self.summary = BodyLabel("", self)
        self.summary.setWordWrap(True)
        self.edit_button = TransparentPushButton(self._edit_button_text, self)
        qss = "TransparentPushButton:enabled { color: --ThemeColorPrimary; }"
        setCustomStyleSheet(self.edit_button, qss, qss)

        self.hbox.addWidget(self.summary, stretch=1)
        self.hbox.addWidget(self.edit_button)
        self._editor_dialog = None

        if cfg.get_value("keep_after_completion", False) is False:
            self._set_after_completion_config([], POWER_ACTION_NONE, persist=False)

        self.edit_button.installEventFilter(ToolTipFilter(self))
        self.summary.installEventFilter(ToolTipFilter(self.summary, position=ToolTipPosition.TOP))

        self.edit_button.clicked.connect(self._show_editor)
        # 抑制状态决定摘要口径，必须在首次 refresh_from_config 之前就绪。
        # 此刻队列逻辑尚未运行，抑制开关必为关。
        self._completion_suppressed = False
        mediator.completion_suppressed_changed.connect(self._on_completion_suppressed_changed)
        self.retranslateUi()

    def _summary_text(self, actions: list[str], power_action: str) -> tuple[str, str]:
        exit_names = [self.tr(self._action_text[action]) for action in actions if action in self._action_text]
        exit_targets = [
            name[len(self.tr(self._exit_prefix_text)) :] if name.startswith(self.tr(self._exit_prefix_text)) else name
            for name in exit_names
        ]
        power_text = self.tr(self._power_text.get(power_action, self._none_text))

        if exit_targets:
            exit_text = self.tr(self._joiner_text).join(exit_targets)
            exit_clause = f"{self.tr(self._exit_prefix_text)}{exit_text}"
            if power_action != POWER_ACTION_NONE:
                display_text = f"{exit_clause}{self.tr(self._after_power_text).format(power_text)}"
            else:
                display_text = exit_clause
        else:
            if power_action != POWER_ACTION_NONE:
                display_text = self.tr(self._power_only_text).format(power_text)
            else:
                display_text = self.tr(self._do_nothing_text)

        mode = self.tr(self._saved_text if cfg.get_value("keep_after_completion", False) else self._once_text)
        full_text = f"{display_text}（{mode}）"

        # 动作较多时用换行压缩宽度，完整内容通过悬浮提示查看
        if len(exit_targets) >= 3 and power_action != POWER_ACTION_NONE:
            exit_text = self.tr(self._joiner_text).join(exit_targets)
            display_text = (
                f"{self.tr(self._exit_prefix_text)}{exit_text}\n{self.tr(self._after_power_text).format(power_text)}"
            )

        return display_text, full_text

    def _show_editor(self):
        if self._editor_dialog is not None and self._editor_dialog.isVisible():
            self._editor_dialog.raise_()
            self._editor_dialog.activateWindow()
            return

        # 先刷新摘要，确保界面展示与配置一致
        self.refresh_from_config()
        actions, power_action = get_after_completion_config()
        dialog = QDialog(self.window())
        dialog.setWindowTitle(self.tr("结束后操作"))
        dialog.setWindowModality(Qt.WindowModality.WindowModal)
        dialog.setAttribute(Qt.WA_DeleteOnClose, True)
        dialog_layout = QVBoxLayout(dialog)
        dialog_layout.setContentsMargins(0, 0, 0, 0)
        editor = AfterCompletionActionEditor(
            actions,
            power_action,
            lambda selected_actions, selected_power, permanent: self._apply_from_dialog(
                selected_actions,
                selected_power,
                permanent,
                dialog,
            ),
            dialog,
        )
        dialog_layout.addWidget(editor)
        dialog.resize(360, 280)
        dialog.finished.connect(lambda _: setattr(self, "_editor_dialog", None))
        self._editor_dialog = dialog
        dialog.show()

    def _set_after_completion_config(self, actions: list[str], power_action: str, persist: bool):
        # UI 层统一先规范化一次，避免一次性设置把脏值写入配置。
        normalized_actions, normalized_power = normalize_after_completion_config(actions, power_action)
        if persist:
            set_after_completion_config(normalized_actions, normalized_power)
        else:
            cfg.unsaved_set_value("after_completion_actions", normalized_actions)
            cfg.unsaved_set_value("after_completion_power_action", normalized_power)

    def apply_selection(self, actions: list[str], power_action: str, permanent: bool):
        cfg.unsaved_set_value("keep_after_completion", permanent)
        self._set_after_completion_config(actions, power_action, persist=permanent)
        self.refresh_from_config()
        self._close_dialog()

    def set_from_external(self, actions: list[str], power_action: str):
        # 命令行/定时注入视为一次性设置，不覆盖用户默认偏好
        cfg.unsaved_set_value("keep_after_completion", False)
        self._set_after_completion_config(actions, power_action, persist=False)
        self.refresh_from_config()
        self._close_dialog()

    def _apply_from_dialog(self, actions: list[str], power_action: str, permanent: bool, dialog: QDialog):
        self.apply_selection(actions, power_action, permanent)
        try:
            dialog.close()
        except Exception:
            pass

    def _close_dialog(self):
        if self._editor_dialog is not None:
            try:
                self._editor_dialog.close()
            except Exception:
                pass
            self._editor_dialog = None

    def _hide_editor(self):
        # 兼容外部调用
        self._close_dialog()

    def _on_completion_suppressed_changed(self, suppressed: bool) -> None:
        """收尾动作被排队任务抑制时，摘要如实提示，而不是把配置清空成无。"""
        self._completion_suppressed = suppressed
        self.refresh_from_config()

    def refresh_from_config(self):
        if self._completion_suppressed:
            # 有排队任务：本次收尾不会执行，如实提示用户，配置本身保持不变。
            self.summary.setText(self.tr(self._queued_text))
            self.summary.setToolTip(self.tr(self._queued_tooltip_text))
            return
        actions, power_action = get_after_completion_config()
        summary_text, full_text = self._summary_text(actions, power_action)
        self.summary.setText(summary_text)
        self.summary.setToolTip(full_text)

    def retranslateUi(self):
        self.edit_button.setText(self.tr(self._edit_button_text))
        self.refresh_from_config()
        if self._tool_tip_text:
            self.setToolTip(self.tr(self._tool_tip_text))


class FarmingInterface(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent=parent)
        # objectName 由 addSubInterface 设置，这里不需要设置
        self.hbox_layout = QHBoxLayout(self)
        self.hbox_layout.setContentsMargins(0, 0, 0, 0)
        self.hbox_layout.setSpacing(Spacing.L)
        self.hbox_layout_left = QVBoxLayout()
        self.hbox_layout_right = QVBoxLayout()

        """
        self.setWidget(self.scroll_widget)
        self.setWidgetResizable(True)
        self.setViewportMargins(0, 0, 0, 5)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)"""

        self.interface_left = FarmingInterfaceLeft()
        self.interface_center = FarmingInterfaceCenter(self.interface_left)
        self.interface_right = FarmingInterfaceRight()
        self.listener = None
        self.hbox_layout_left.addWidget(self.interface_left)
        self.hbox_layout_right.addWidget(self.interface_right)
        # 左右两栏各占一个顶部 Tab 宽，中间占两个
        self.hbox_layout.addLayout(self.hbox_layout_left, stretch=1)
        self.hbox_layout.addWidget(self.interface_center, stretch=2)
        self.hbox_layout.addLayout(self.hbox_layout_right, stretch=1)
        # self.setStyleSheet("border: 1px solid black;")
        # 启动快捷键监听

        self._listener_start()
        mediator.hotkey_listener_stop_signal.connect(self._listener_stop)
        mediator.hotkey_listener_start_signal.connect(self._listener_start)

    def _listener_stop(self):
        if self.listener:
            self.listener.stop()
            self.listener = None

    def _listener_start(self):
        self._listener_stop()
        try:
            self.listener = ExactGlobalHotKeys(
                {
                    cfg.shutdown_hotkey: self.my_stop_shortcut,
                    cfg.pause_hotkey: self.my_pause_and_resume,
                    cfg.resume_hotkey: self.my_pause_and_resume,
                }
            )
            self.listener.start()
        except ValueError:
            self.listener = None
            log.error("快捷键监听启动失败，请确认设置的快捷键格式有效")

    def my_stop_shortcut(self):
        mediator.link_start.emit()

    def my_pause_and_resume(self):
        mediator.pause_resume.emit()

    def resizeEvent(self, event):
        super().resizeEvent(event)


class _FarmingPanel(BaseSettingLayout):
    def __init__(self, parent=None):
        super().__init__(box_type=2, parent=parent)
        self.setContentsMargins(0, 0, 0, 0)
        self.BoxLayout.setSpacing(0)

    def _add_header(self):
        self.header = QHBoxLayout()
        self.header.setContentsMargins(Spacing.L, 0, Spacing.L, 0)
        self.header.setSpacing(Spacing.S)
        self.title = StrongBodyLabel(self)
        setFont(self.title, FontSize.BODY_LARGE, QFont.DemiBold)
        self.title.setFixedHeight(46)
        self.header.addWidget(self.title, 1)
        self.add(self.header)
        self.add(HorizontalSeparator())

    def _border_color(self):
        return theme_palette().farming_border


class FarmingInterfaceLeft(_FarmingPanel):
    def __init__(self, parent=None):
        super().__init__(parent=parent)

        self.setObjectName("FarmingInterfaceLeft")

        self.my_script = None
        self._game_lock_path = None
        self._active_lock_lease: tuple[object, GameControlLock] | None = None

        self.__init_widget()
        self.__init_card()
        self.__init_layout()

        self.connect_mediator()

        LanguageManager().register_component(self)

    def __init_widget(self):
        self.setting_layout = QVBoxLayout()
        self.setting_layout.setContentsMargins(Spacing.S, 0, Spacing.S, Spacing.L)
        self.setting_layout.setSpacing(0)
        self.setting_options = QVBoxLayout()
        self.setting_options.setSpacing(0)
        self.add(self.setting_layout)

    def __init_card(self):
        # 窗口设置是每次运行都做的全局设置，不是可勾选的任务；它的 ChangePageButton 要最先建，
        # default_page 按 toggle_button_group 的插入顺序取按钮
        self.window_setting_row = HoverRow()
        self.window_setting_label = BaseLabel(QT_TRANSLATE_NOOP("BaseLabel", "窗口设置"))
        self.window_setting_label.hBoxLayout.setContentsMargins(0, 0, 0, 0)
        self.window_setting_icon = IconWidget(FluentIcon.APPLICATION)
        self.window_setting_separator = HorizontalSeparator()
        self.resonate_separator = HorizontalSeparator()
        self.window_setting_button = ChangePageButton("set_windows")
        self.window_setting_button.button.toggled.connect(self.window_setting_row.set_selected)

        self.daily_task = CheckBoxWithButton(
            "daily_task",
            QT_TRANSLATE_NOOP("CheckBoxWithButton", "日常任务"),
            None,
            "daily_task",
        )

        self.get_reward = CheckBoxWithButton(
            "get_reward",
            QT_TRANSLATE_NOOP("CheckBoxWithButton", "领取奖励"),
            None,
            "get_reward",
        )
        self.buy_enkephalin = CheckBoxWithButton(
            "buy_enkephalin",
            QT_TRANSLATE_NOOP("CheckBoxWithButton", "狂气换体"),
            None,
            "buy_enkephalin",
        )
        self.mirror = CheckBoxWithButton(
            "mirror",
            QT_TRANSLATE_NOOP("CheckBoxWithButton", "坐牢设置"),
            None,
            "mirror",
        )
        self.resonate_with_Ahab = CheckBoxWithButton(
            "resonate_with_Ahab",
            QT_TRANSLATE_NOOP("CheckBoxWithButton", "亚哈共鸣"),
            None,
            None,
            tips=QT_TRANSLATE_NOOP("CheckBoxWithButton", "都是你的错，以实玛利！"),
        )

        self.select_all = NormalTextButton(QT_TRANSLATE_NOOP("NormalTextButton", "全选"), "select_all")
        self.select_all.clicked.connect(self.select_all_function)

        self.clear_all = NormalTextButton(QT_TRANSLATE_NOOP("NormalTextButton", "清空"), "clear_all")
        self.clear_all.clicked.connect(self.clear_all_function)

        self.then = BaseLabel(QT_TRANSLATE_NOOP("BaseLabel", "任务结束后"))
        self.then.hBoxLayout.setContentsMargins(0, 0, 0, 0)

        # 不传 parent：Tab 顺序按 parent 关系建立的先后，传了会排在任务列表前面
        self.after_completion_selector = AfterCompletionSelector()
        self.link_start_button = NormalTextButton("Link Start!", "link_start")
        self.link_start_button.clicked.connect(self.start_and_stop_tasks)
        start = self.link_start_button.button
        start.setFixedHeight(46)
        setFont(start, FontSize.BODY_LARGE, QFont.DemiBold)
        qss = """
            PushButton:enabled { background-color: $farming_start; color: $text; border: none; }
            PushButton:enabled:hover { background-color: $hover; }
            PushButton:enabled:pressed { background-color: $pressed; }
        """

        def start_style(dark):
            color = theme_palette(dark).farming_start
            return render_qss(
                qss, is_dark=dark, text=on_accent(color), hover=color.lighter(115), pressed=color.darker(110)
            )

        setCustomStyleSheet(start, start_style(False), start_style(True))
        self.play_icon = FluentIcon.PLAY_SOLID.icon(Theme.DARK)
        start.setIcon(self.play_icon)
        self.pause_resume_button = NormalTextButton(QT_TRANSLATE_NOOP("NormalTextButton", "暂停"), "pause_resume", 0)
        self.pause_resume_button.clicked.connect(self.pause_or_resume_tasks)
        self.pause_resume_button.button.setFixedHeight(46)
        self.pause_resume_button.setVisible(False)

    def __init_layout(self):
        self.window_setting_row.setFixedHeight(TASK_ROW_HEIGHT)
        fit_task_row_button(self.window_setting_button.button)
        row = QHBoxLayout(self.window_setting_row)
        row.setContentsMargins(*TASK_ROW_MARGINS)
        row.setSpacing(0)
        # 图标放在勾选框的位置、和方框一样大，文字和下面各任务的文字对齐
        check_box = self.daily_task.box.check_box
        option = QStyleOptionButton()
        check_box.initStyleOption(option)
        indicator = check_box.style().subElementRect(QStyle.SE_CheckBoxIndicator, option, check_box)
        text = check_box.style().subElementRect(QStyle.SE_CheckBoxContents, option, check_box)
        self.window_setting_icon.setFixedSize(indicator.size())
        row.addSpacing(indicator.left())
        row.addWidget(self.window_setting_icon)
        row.addSpacing(text.left() - indicator.right() - 1)
        row.addWidget(self.window_setting_label, 1)
        row.addWidget(self.window_setting_button)
        # 两条分割线外的窗口设置和亚哈共鸣每次运行都生效，不算任务、不参与排序，也不归全选/清空管
        self.setting_options.addWidget(self.window_setting_row)
        self.setting_options.addSpacing(Spacing.XS)
        self.setting_options.addWidget(self.window_setting_separator)
        self.setting_options.addSpacing(Spacing.XS)
        self.setting_options.addWidget(self.daily_task)
        self.setting_options.addWidget(self.get_reward)
        self.setting_options.addWidget(self.buy_enkephalin)
        self.setting_options.addWidget(self.mirror)
        self.setting_layout.addLayout(self.setting_options)
        self.setting_layout.addStretch(1)
        self.setting_layout.addWidget(self.resonate_separator)
        self.setting_layout.addSpacing(Spacing.XS)
        self.setting_layout.addWidget(self.resonate_with_Ahab)

        self.hbox_button = QHBoxLayout()
        self.hbox_button.setSpacing(Spacing.S)
        self.hbox_button.setContentsMargins(Spacing.S, Spacing.S, Spacing.S, Spacing.S)
        self.hbox_button.addWidget(self.select_all)
        self.hbox_button.addWidget(self.clear_all)

        self.setting_layout.addLayout(self.hbox_button)

        self.setting_layout.addWidget(HorizontalSeparator())
        footer = QVBoxLayout()
        footer.setSpacing(Spacing.S)
        footer.setContentsMargins(Spacing.S, Spacing.S, Spacing.S, 0)
        footer.addWidget(self.then)
        footer.addWidget(self.after_completion_selector)
        self.action_button_layout = QHBoxLayout()
        self.action_button_layout.setSpacing(Spacing.S)
        self.action_button_layout.addWidget(self.link_start_button, 1)
        self.action_button_layout.addWidget(self.pause_resume_button)
        footer.addLayout(self.action_button_layout)
        self.setting_layout.addLayout(footer)

    @staticmethod
    def select_all_function():
        for check_box in task_check_box[:4]:
            check_box.setChecked(True)

    @staticmethod
    def clear_all_function():
        for check_box in task_check_box[:4]:
            check_box.setChecked(False)

    def stop_AALC(self):
        log.debug("即将关闭AALC")
        try:
            self.after_completion_selector._hide_editor()
        except Exception:
            pass
        sys.exit(0)

    def check_setting(self):
        # 检测是否有未保存的镜牢队伍设置
        if self.parent().parent().findChild(TeamSettingCard):
            list(self.parent().parent().parent().pivot.items.values())[-1].click()
            mediator.save_warning.emit()
            return False

        if cfg.mirror:
            # 判断是否启用了自动切换困牢
            if cfg.auto_hard_mirror:
                from datetime import datetime

                if cfg.last_auto_change == 1715990400:
                    cfg.set_value("last_auto_change", datetime.now().timestamp())
                    cfg.flush()
                if check_hard_mirror_time():
                    log.info("识别到新的困牢周期，自动切换困难镜牢，设置困牢次数为3")
                    cfg.set_value("last_auto_change", datetime.now().timestamp())
                    cfg.set_value("hard_mirror", True)
                    cfg.set_value("hard_mirror_chance", 3)
                    cfg.flush()
                # 自动切换到困难模式时，同步保留困难模式开关状态
                if cfg.hard_mirror_chance > 0:
                    cfg.set_value("hard_mirror", True)
                    log.debug(f"困难镜牢模式启用中，剩余次数：{cfg.hard_mirror_chance}")

            # 检查队伍配置状况
            teams_be_select = sum(1 for team in cfg.teams_be_select if team)
            if teams_be_select != cfg.teams_be_select_num:
                cfg.normalize_and_sync_team_state()
                cfg.flush()

            if cfg.teams_be_select_num == 0:
                message = self.tr("没有启用任何队伍，请选择一个队伍进行镜牢任务")
                mediator.warning.emit(message)
                return False

            # 检测是否有未配置角色选择的队伍
            teams_be_select = cfg.get_value("teams_be_select")
            for index in (i for i, t in enumerate(teams_be_select) if t is True):
                team_setting: TeamSetting = cfg.config.teams[f"{index + 1}"]
                if team_setting.sinners_be_select == 0:
                    message = self.tr("存在未配置角色选择的队伍：TEAM_{0}")
                    mediator.warning.emit(message.format(index + 1))
                    return False

            # 检测配置的队伍能否顺利执行
            useful = False
            hard = bool(cfg.hard_mirror)
            teams_be_select = cfg.get_value("teams_be_select")
            for index in (i for i, t in enumerate(teams_be_select) if t is True):
                team_setting: TeamSetting = cfg.config.teams[f"{index + 1}"]
                if team_setting.fixed_team_use is False:
                    useful = True
                    break
                if team_setting.fixed_team_use_select == 1 and hard is False:
                    useful = True
                    break
                if team_setting.fixed_team_use_select == 0 and hard is True:
                    useful = True
                    break
            if useful is False:
                if hard:
                    message = self.tr("启用了困牢，但是无可用于困牢的队伍")
                else:
                    message = self.tr("启用了普牢，但是无可用于普牢的队伍")
                mediator.warning.emit(message)
                return False

        if cfg.daily_task is False and cfg.get_reward is False and cfg.buy_enkephalin is False and cfg.mirror is False:
            mediator.tasks_warning.emit()
            return False

    def start_and_stop_tasks(self):
        # 设置按下启动与停止按钮时，其他模块的启用与停用
        current_text = self.link_start_button.get_text()
        if current_text == "Link Start!":
            tools_interface = getattr(self.window(), "tools_interface", None)
            if tools_interface is not None and tools_interface.schemacraft_running():
                log.warning("图式构筑正在运行，请先停止后再启动主任务")
                return
            # 启动前检查设置，防呆
            if self.check_setting() is False:
                return
            self.link_start_button.set_text("S t o p !")
            self.sync_pause_resume_button()
            self._disable_setting(self.parent())
            self.create_and_start_script()
        else:
            if cfg.set_reduce_miscontact and cfg.simulator is False:
                # 手动停止时仍需恢复游戏窗口，但这里不再要求抢前台。
                screen.reset_win(activate=False)
            else:
                if cfg.simulator_type == 0:
                    from module.automation.input_handlers.simulator.mumu_control import (
                        MumuControl,
                    )

                    while True:
                        try:
                            MumuControl.clean_connect()
                            break
                        except Exception:
                            continue
                else:
                    from module.automation.input_handlers.simulator.simulator_control import (
                        SimulatorControl,
                    )

                    while True:
                        try:
                            SimulatorControl.clean_connect()
                            break
                        except Exception:
                            continue
            self.link_start_button.set_text("Link Start!")
            self._enable_setting(self.parent())
            self.reset_pause_resume_button()
            mediator.refresh_teams_order.emit()
            # 检查线程是否仍在运行，如果仍在运行则执行清理，否则跳过（因为脚本已自行清理）
            thread_was_running = self.my_script is not None and self.my_script.isRunning()
            self.stop_script()
            if thread_was_running:
                auto.clear_img_cache()
            mediator.mirror_bar_kill_signal.emit()

    def _apply_schedule_tasks(self, schedule_id: str) -> tuple[tuple[str, ...], str]:
        exit_task = cfg.get_value(schedule_id + "_task_exit")
        actions, power_action = autodaily_exit_to_after_completion_config(exit_task)
        autodaily_task = cfg.get_value(schedule_id + "_task")
        boxes = (
            self.daily_task.box,
            self.get_reward.box,
            self.buy_enkephalin.box,
            self.mirror.box,
        )
        for enabled, box in zip(autodaily_task, boxes):
            if enabled:
                box.set_check_true()
            else:
                box.set_check_false()
        return tuple(actions), power_action

    def start_tasks_from_command(self, request: StartRequest | None = None):
        """Start a command/scheduled task without toggling a running task to stop."""
        if self.my_script is not None and self.my_script.isRunning():
            log.warning("收到命令行或定时启动请求，但已有脚本正在运行，本次启动请求已安全跳过")
            return
        if self.link_start_button.get_text() != "Link Start!":
            log.warning("启动按钮状态与脚本线程不一致，已恢复为空闲状态后继续定时启动")
            self._on_script_finished()
        if request is None:
            self.start_and_stop_tasks()
            return

        tools_interface = getattr(self.window(), "tools_interface", None)
        if tools_interface is not None and tools_interface.schemacraft_running():
            log.warning("图式构筑正在运行，请先停止后再启动主任务")
            return

        lease = self._acquire_game_lock_or_warn()
        if lease is None:
            return

        try:
            after_completion = request.after_completion
            if request.schedule_id is not None:
                after_completion = self._apply_schedule_tasks(request.schedule_id)
            if self.check_setting() is False:
                lease.release()
                return
            if after_completion is not None:
                actions, power_action = after_completion
                self.after_completion_selector.set_from_external(list(actions), power_action)
        except Exception as exc:
            lease.release()
            log.error(f"准备命令行任务失败: {exc}")
            return

        self.link_start_button.set_text("S t o p !")
        self.sync_pause_resume_button()
        self._disable_setting(self.parent())
        self.create_and_start_script(lease=lease)

    def _restore_start_button_ui(self):
        self.link_start_button.set_text("Link Start!")
        if self.parent() is not None:
            self._enable_setting(self.parent())
        self.reset_pause_resume_button()

    def _on_script_finished(self):
        # 自然结束只做 UI 收尾；不要复用“手动停止”入口，否则会重复触发窗口清理。
        log.debug("脚本自然结束，执行 UI 收尾，不再重复重置游戏窗口")
        self._restore_start_button_ui()
        mediator.refresh_teams_order.emit()
        mediator.mirror_bar_kill_signal.emit()

    def _disable_setting(self, parent):
        for child in parent.children():
            # 跳过非 QWidget 类型的子对象（如信号、槽等）
            if not isinstance(child, QWidget):
                continue
            if child.objectName() in ("link_start", "pause_resume"):
                continue
            if isinstance(child, (ChangePageButton, CustomSegmentedWidget)):
                continue
            # 检查是否为目标控件类型
            if isinstance(
                child,
                (
                    ToSettingButton,
                    CheckBox,
                    PushButton,
                    ComboBox,
                    BaseCheckBox,
                    BaseSpinBox,
                    LineEdit,
                    TransparentToolButton,
                ),
            ):
                child.setEnabled(False)
            else:
                # 递归处理子部件的子部件（如布局中的嵌套控件）
                self._disable_setting(child)

    def _enable_setting(self, parent):
        for child in parent.children():
            # 跳过非 QWidget 类型的子对象（如信号、槽等）
            if not isinstance(child, QWidget):
                continue
            if isinstance(child, (ChangePageButton, CustomSegmentedWidget)):
                continue
            # 检查是否为目标控件类型
            if isinstance(
                child,
                (
                    ToSettingButton,
                    CheckBox,
                    PushButton,
                    ComboBox,
                    BaseCheckBox,
                    BaseSpinBox,
                    LineEdit,
                    TransparentToolButton,
                ),
            ):
                child.setEnabled(True)
            else:
                # 递归处理子部件的子部件（如布局中的嵌套控件）
                self._enable_setting(child)

    def _release_lease_for(self, script: object) -> None:
        if self._active_lock_lease is not None and self._active_lock_lease[0] is script:
            _, lease = self._active_lock_lease
            self._active_lock_lease = None
            lease.release()

    def _on_script_thread_finished(self, script: object, lease: GameControlLock) -> None:
        lease.release()
        if self._active_lock_lease is not None and self._active_lock_lease[0] is script:
            self._active_lock_lease = None

    def _acquire_game_lock_or_warn(self) -> GameControlLock | None:
        lock_path = self._game_lock_path or game_lock_path_for_config(cfg)
        lease = acquire_game_control_lock(lock_path)
        if lease is None:
            log.warning("无法获取游戏控制锁：已有任务正在操作游戏")
            self._restore_start_button_ui()
            InfoBar.warning(
                title=self.tr("无法启动任务"),
                content=self.tr("已有任务正在操作游戏，请等待其结束后再试"),
                orient=Qt.Horizontal,
                isClosable=True,
                duration=5000,
                position=InfoBarPosition.TOP_RIGHT,
                parent=self.window(),
            )
            return None
        return lease

    def create_and_start_script(self, *, lease: GameControlLock | None = None):
        if lease is None:
            lease = self._acquire_game_lock_or_warn()
            if lease is None:
                return
        try:
            msg = "开始进行所有任务"
            log.info(msg)
            ui_log_dispatcher.clear()
            # 启动脚本线程
            script = my_script_task()
            self.my_script = script
            # 设置脚本线程为守护(当程序被关闭，一起停止)
            script.daemon = True
            self._active_lock_lease = (script, lease)
            script.finished.connect(lambda s=script, lk=lease: self._on_script_thread_finished(s, lk))
            script.finished.connect(mediator.script_finished.emit)
            script.start()
        except Exception as e:
            lease.release()
            if self._active_lock_lease is not None and self._active_lock_lease[1] is lease:
                self._active_lock_lease = None
            self.my_script = None
            log.error(f"启动脚本失败: {e}")
            self._restore_start_button_ui()

    def stop_script(self):
        script = self.my_script
        if script and script.isRunning():
            log.debug("正在终止脚本线程...")
            script.terminate()  # 终止线程
            script.wait(1000)
        if script is not None and not script.isRunning():
            self._release_lease_for(script)

    def my_stop_shortcut(self):
        current_text = self.link_start_button.get_text()
        if current_text != "Link Start!":
            self.link_start_button.be_click()

    def pause_or_resume_tasks(self):
        if self.link_start_button.get_text() == "Link Start!":
            self.reset_pause_resume_button()
            return
        auto.set_pause()
        self.sync_pause_resume_button()

    def sync_pause_resume_button(self):
        if self.link_start_button.get_text() == "Link Start!":
            self.reset_pause_resume_button()
            return
        paused = False
        try:
            paused = auto.check_pause()
        except Exception as e:
            log.debug(f"同步暂停状态失败: {e}")
        self.link_start_button.button.setIcon(None)
        if paused:
            self.pause_resume_button.set_text(self.tr("继续"))
        else:
            self.pause_resume_button.retranslateUi()
        self.pause_resume_button.setVisible(True)

    def reset_pause_resume_button(self):
        self.link_start_button.button.setIcon(self.play_icon)
        try:
            if auto.check_pause():
                auto.set_pause()
        except Exception as e:
            log.debug(f"重置暂停状态失败: {e}")
        self.pause_resume_button.setVisible(False)

    def connect_mediator(self):
        # 连接所有可能信号
        screen.set_stop_callback(mediator.link_start.emit)
        set_task_hooks(create_ui_task_hooks())
        mediator.link_start.connect(self.my_stop_shortcut)
        mediator.pause_resume.connect(self.pause_or_resume_tasks)
        mediator.kill_signal.connect(self.stop_AALC)
        # 自动任务只能启动，不能切换为停止当前任务。
        mediator.finished_signal.connect(self.start_tasks_from_command)
        mediator.script_finished.connect(self._on_script_finished)

    def retranslateUi(self):
        self.window_setting_label.retranslateUi()
        self.daily_task.retranslateUi()
        self.get_reward.retranslateUi()
        self.buy_enkephalin.retranslateUi()
        self.mirror.retranslateUi()
        self.resonate_with_Ahab.retranslateUi()

        self.then.retranslateUi()
        self.after_completion_selector.retranslateUi()
        self.select_all.retranslateUi()
        self.clear_all.retranslateUi()
        self.sync_pause_resume_button()


class FarmingInterfaceCenter(_FarmingPanel):
    def __init__(self, left: FarmingInterfaceLeft, parent=None):
        super().__init__(parent=parent)
        self._add_header()
        tasks = (left.daily_task, left.get_reward, left.buy_enkephalin, left.mirror)
        self.labels = [left.window_setting_label.label, *(task.box.check_box for task in tasks)]
        self.setObjectName("FarmingInterfaceCenter")
        self.__init_widget()
        self.__init_card()
        self.__init_layout()
        self.__init_setting()
        self._update_header()

        self.connect_mediator()

        LanguageManager().register_component(self)

    def __init_widget(self):
        self.setting_page = PopUpAniStackedWidget(self)
        self.pivot_stack = QStackedWidget(self)

    def __init_card(self):
        self.set_windows = PageSetWindows(self)
        self.daily_task = PageDailyTask(self)
        self.get_reward = PageGetPrize(self)
        self.buy_enkephalin = PageLunacyToEnkephalin(self)
        self.mirror = PageMirror(self)

    def __init_layout(self):
        self.setting_page.addWidget(self.set_windows)
        self.setting_page.addWidget(self.daily_task)
        self.setting_page.addWidget(self.get_reward)
        self.setting_page.addWidget(self.buy_enkephalin)
        self.setting_page.addWidget(self.mirror)
        for page in (self.set_windows, self.daily_task, self.get_reward, self.buy_enkephalin, self.mirror):
            self.pivot_stack.addWidget(page.pivot)
        self.setting_page.currentChanged.connect(self.pivot_stack.setCurrentIndex)
        self.pivot_stack.setFixedSize(192, 33)
        self.header.addWidget(self.pivot_stack)
        self.add(self.setting_page)
        self.setting_page.currentChanged.connect(self._update_header)

    def _update_header(self):
        self.title.setText(self.labels[self.setting_page.currentIndex()].text())
        self.pivot_stack.setVisible(self.setting_page.currentWidget().vbox_advanced.count() > 0)

    def __init_setting(self):
        self.setting_page.setCurrentIndex(cfg.get_value("default_page"))
        list(toggle_button_group.items())[cfg.get_value("default_page")][1].setChecked(True)

    def switch_to_page(self, target: str):
        try:
            """切换页面（带越界保护）"""
            page_index = page_name_and_index[target]
            self.setting_page.setCurrentIndex(page_index)  # 当调用 setCurrentIndex 时，StackedWidget 会自动播放过渡动画
            cfg.set_value("default_page", page_index)
        except Exception as e:
            log.error(f"【异常】switch_to_page 出错：{type(e).__name__}:{e}")

    def connect_mediator(self):
        # 连接所有可能信号
        mediator.switch_page.connect(self.switch_to_page)

    def retranslateUi(self):
        self.set_windows.retranslateUi()
        self.daily_task.retranslateUi()
        self.get_reward.retranslateUi()
        self.buy_enkephalin.retranslateUi()
        self.mirror.retranslateUi()
        self._update_header()


class FarmingInterfaceRight(_FarmingPanel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._add_header()
        self.scroll_log_edit = PlainTextEdit()
        self.scroll_log_edit.setReadOnly(True)
        self.scroll_log_edit.setMaximumBlockCount(ui_log_dispatcher.max_lines)

        self.empty_log = QWidget()
        empty = QVBoxLayout(self.empty_log)
        empty.setContentsMargins(Spacing.XXL, 0, Spacing.XXL, 0)
        empty.setSpacing(Spacing.S)
        icon = IconWidget(LiveColoredIcon(FluentIcon.DOCUMENT, lambda: theme_palette().icon_secondary))
        icon.setFixedSize(32, 32)
        self.empty_title = StrongBodyLabel()
        self.empty_title.setTextColor(theme_palette(False).text_secondary, theme_palette(True).text_secondary)
        self.empty_hint = BodyLabel()
        self.empty_hint.setTextColor(theme_palette(False).text_muted, theme_palette(True).text_muted)
        self.empty_hint.setWordWrap(True)
        self.empty_hint.setAlignment(Qt.AlignCenter)
        empty.addStretch()
        empty.addWidget(icon, alignment=Qt.AlignHCenter)
        empty.addWidget(self.empty_title, alignment=Qt.AlignHCenter)
        empty.addWidget(self.empty_hint)
        empty.addStretch()

        self.content = QStackedLayout()
        self.content.addWidget(self.empty_log)
        self.content.addWidget(self.scroll_log_edit)
        self.BoxLayout.addLayout(self.content, 1)
        self.scroll_log_edit.textChanged.connect(self._update_empty_log)

        self._apply_theme_style()
        self._connect_log_stream()
        self._bootstrap_log_history()

        LanguageManager().register_component(self)
        self.retranslateUi()

    def _apply_theme_style(self):
        setCustomStyleSheet(self.scroll_log_edit, *render_qss_pair(_LOG_TEXT_EDIT_QSS))
        self.scroll_log_edit.layer.hide()  # 隐藏指示线

    def _connect_log_stream(self):
        ui_log_dispatcher.new_lines.connect(self._handle_new_lines)
        ui_log_dispatcher.cleared.connect(self._handle_log_cleared)

    def _bootstrap_log_history(self):
        history = ui_log_dispatcher.snapshot()
        if history:
            self._append_lines(history, force_scroll=True)

    def _handle_new_lines(self, lines: list[str]):
        self._append_lines(lines)

    def _append_lines(self, lines: list[str], force_scroll: bool = False):
        if not lines:
            return
        scrollbar = self.scroll_log_edit.verticalScrollBar()
        at_bottom = scrollbar.value() == scrollbar.maximum()
        for line in lines:
            self.scroll_log_edit.appendPlainText(line)
        if force_scroll or at_bottom:
            self.scroll_log_edit.moveCursor(QTextCursor.End)

    def _handle_log_cleared(self):
        self.scroll_log_edit.clear()

    def _update_empty_log(self):
        self.content.setCurrentWidget(
            self.empty_log if self.scroll_log_edit.document().isEmpty() else self.scroll_log_edit
        )

    def retranslateUi(self):
        self.title.setText(self.tr("运行日志"))
        self.empty_title.setText(self.tr("暂无日志"))
        self.empty_hint.setText(self.tr("任务开始后，日志显示在这里"))


if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = FarmingInterface()
    LanguageManager().retranslate_registered()
    w.show()
    app.exec()
