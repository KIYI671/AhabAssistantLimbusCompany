import sys
from typing import Callable

from PySide6.QtCore import QT_TRANSLATE_NOOP, Qt, Signal
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QSizePolicy,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CheckBox,
    ComboBox,
    FlyoutViewBase,
    PlainTextEdit,
    PopUpAniStackedWidget,
    PrimaryPushButton,
    PushButton,
    SimpleCardWidget,
    SpinBox,
    ToolTipFilter,
    ToolTipPosition,
    TransparentToolButton,
    setCustomStyleSheet,
)

from app import mediator
from app.base_combination import CheckBoxWithButton
from app.base_tools import BaseLabel, NormalTextButton, ToSettingButton
from app.common.log_dispatcher import ui_log_dispatcher
from app.common.theme import Spacing, render_qss_pair
from app.common.value_store import ModelStore
from app.language_manager import LanguageManager
from app.page_card import (
    PageCard,
    PageDailyTask,
    PageGetPrize,
    PageLunacyToEnkephalin,
    PageMirror,
    PageSetWindows,
)
from app.task_queue.queue_model import TaskListModel
from app.task_queue.queue_panel import WINDOW_SETTINGS_ID, TaskQueuePanel
from app.task_queue.texts import task_type_name
from app.team_setting_card import TeamSettingCard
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
from module.config import cfg
from module.config.task_queue import AfterCompletion, MirrorTask
from module.game_and_screen import screen
from module.hotkey_listener import ExactGlobalHotKeys
from module.logger import log
from module.system_actions import (
    get_after_completion_config,
    set_after_completion_config,
)
from tasks.base.run_plan import Problem, RunPlan, plan_for_request, plan_problem
from tasks.base.script_task_scheme import refresh_auto_hard_mirror
from tasks.base.task_hooks import set_task_hooks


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
        border: 1px solid $border;
        padding: $spacing_m;
    }
"""


class AfterCompletionSelector(SimpleCardWidget):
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
        self._schedule_prefix_text = QT_TRANSLATE_NOOP("AfterCompletionSelector", "定时任务「{0}」：{1}")
        self._command_prefix_text = QT_TRANSLATE_NOOP("AfterCompletionSelector", "命令行指定：{0}")
        self._legacy_schedule_name_text = QT_TRANSLATE_NOOP("AfterCompletionSelector", "定时执行 {0}")
        self._queued_text = QT_TRANSLATE_NOOP("AfterCompletionSelector", "存在另一定时任务")
        self._queued_tooltip_text = QT_TRANSLATE_NOOP(
            "AfterCompletionSelector",
            "还有排队中的自动任务，本次任务结束后不会执行收尾动作，待全部任务完成后由最后一个任务执行",
        )

        self.hbox = QHBoxLayout(self)
        self.hbox.setContentsMargins(Spacing.L, Spacing.S, Spacing.S, Spacing.S)
        self.hbox.setSpacing(Spacing.S)

        self.summary = BodyLabel("", self)
        self.summary.setWordWrap(True)
        self.edit_button = PushButton(self._edit_button_text, self)
        self.edit_button.setMinimumWidth(72)

        self.hbox.addWidget(self.summary, stretch=1)
        self.hbox.addWidget(self.edit_button)
        self._editor_dialog = None

        # 仅本次设置与运行期覆盖只保留在内存，不写回 config.yaml
        self._once: tuple[list[str], str] | None = None
        self._run_override: tuple[str | None, list[str], str] | None = None

        self.edit_button.installEventFilter(ToolTipFilter(self))
        self.summary.installEventFilter(ToolTipFilter(self.summary, position=ToolTipPosition.TOP))

        self.edit_button.clicked.connect(self._show_editor)
        # 抑制状态决定摘要口径，必须在首次 refresh_from_config 之前就绪。
        # 此刻队列逻辑尚未运行，抑制开关必为关。
        self._completion_suppressed = False
        mediator.completion_suppressed_changed.connect(self._on_completion_suppressed_changed)
        self.retranslateUi()

    def _effective(self) -> tuple[list[str], str]:
        if self._once is not None:
            return self._once
        return get_after_completion_config()

    def _summary_text(self, actions: list[str], power_action: str, once: bool) -> tuple[str, str]:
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

        mode = self.tr(self._once_text if once else self._saved_text)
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
        actions, power_action = self._effective()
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

    def apply_selection(self, actions: list[str], power_action: str, permanent: bool):
        normalized = normalize_after_completion_config(actions, power_action)
        if permanent:
            set_after_completion_config(*normalized)
            self._once = None
        else:
            self._once = normalized
        self.refresh_from_config()
        self._close_dialog()

    def once_after_completion(self) -> AfterCompletion | None:
        if self._once is None:
            return None
        actions, power_action = self._once
        return AfterCompletion(actions=actions, power_action=power_action)

    def legacy_schedule_label(self, schedule_id: str) -> str:
        suffix = schedule_id.removeprefix("autodaily")
        number = suffix if suffix else "1"
        return self.tr(self._legacy_schedule_name_text).format(number)

    def show_run(self, schedule_name: str | None, after_completion: AfterCompletion) -> None:
        actions, power_action = after_completion.normalized()
        self._run_override = (schedule_name, actions, power_action)
        self.refresh_from_config()

    def clear_run(self) -> None:
        if self._run_override is not None:
            self._run_override = None
            self.refresh_from_config()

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
        if self._run_override is not None:
            name, actions, power_action = self._run_override
            summary_text, full_text = self._summary_text(actions, power_action, once=True)
            if name is not None:
                summary_text = self.tr(self._schedule_prefix_text).format(name, summary_text)
                full_text = self.tr(self._schedule_prefix_text).format(name, full_text)
            else:
                summary_text = self.tr(self._command_prefix_text).format(summary_text)
                full_text = self.tr(self._command_prefix_text).format(full_text)
        else:
            actions, power_action = self._effective()
            summary_text, full_text = self._summary_text(actions, power_action, once=self._once is not None)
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
        self.interface_center = FarmingInterfaceCenter(can_edit=self.interface_left.is_editable)
        self.interface_right = FarmingInterfaceRight()
        self.listener = None
        self.hbox_layout_left.addWidget(self.interface_left)
        self.hbox_layout_right.addWidget(self.interface_right)
        # 左右两栏各占一个顶部 Tab 宽，中间占两个
        self.hbox_layout.addLayout(self.hbox_layout_left, stretch=1)
        self.hbox_layout.addWidget(self.interface_center, stretch=2)
        self.hbox_layout.addLayout(self.hbox_layout_right, stretch=1)

        panel = self.interface_left.task_panel
        panel.itemSelected.connect(self.interface_center.show_item)
        panel.changed.connect(self._on_queue_changed)
        self.interface_center.taskChanged.connect(self._on_task_param_changed)
        self.interface_left.editingLockChanged.connect(self.interface_center.set_read_only)
        panel.select(cfg.last_selected_task)
        # 启动快捷键监听

        self._listener_start()
        mediator.hotkey_listener_stop_signal.connect(self._listener_stop)
        mediator.hotkey_listener_start_signal.connect(self._listener_start)

    def _on_queue_changed(self):
        cfg.save()

    def _on_task_param_changed(self):
        cfg.save()
        self.interface_left.task_model.refresh_titles()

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


class FarmingInterfaceLeft(QWidget):
    editingLockChanged = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent=parent)

        self.setObjectName("FarmingInterfaceLeft")

        self.my_script = None
        self._running_plan: RunPlan | None = None
        self._editing_locked = False

        self.__init_widget()
        self.__init_card()
        self.__init_layout()

        self.connect_mediator()

        LanguageManager().register_component(self)

    def is_editable(self) -> bool:
        return not self._editing_locked

    def set_editing_locked(self, locked: bool) -> None:
        locked = bool(locked)
        self._editing_locked = locked
        self.task_model.set_locked(locked)
        self.editingLockChanged.emit(locked)

    def __init_widget(self):
        self.hbox_layout = QVBoxLayout(self)
        self.hbox_layout.setContentsMargins(0, 0, 0, 0)

    def __init_card(self):
        self.task_model = TaskListModel(
            lambda: cfg.config.task_queue,
            task_type_name,
            can_edit=self.is_editable,
            parent=self,
        )
        self.task_panel = TaskQueuePanel(self.task_model, self)
        self.resonate_with_Ahab = CheckBoxWithButton(
            "resonate_with_Ahab",
            QT_TRANSLATE_NOOP("CheckBoxWithButton", "亚哈共鸣"),
            None,
            None,
            tips=QT_TRANSLATE_NOOP("CheckBoxWithButton", "都是你的错，以实玛利！"),
        )
        self.task_panel.add_global_row(self.resonate_with_Ahab)

        self.then = BaseLabel(QT_TRANSLATE_NOOP("BaseLabel", "之后"))
        self.then.hBoxLayout.setContentsMargins(0, 0, 0, 0)

        # 不传 parent：Tab 顺序按 parent 关系建立的先后，传了会排在任务列表前面
        self.after_completion_selector = AfterCompletionSelector()
        self.link_start_button = NormalTextButton("Link Start!", "link_start", 0)
        self.link_start_button.clicked.connect(self.start_and_stop_tasks)
        self.link_start_button.button.setMinimumSize(130, 70)
        self.pause_resume_button = NormalTextButton(QT_TRANSLATE_NOOP("NormalTextButton", "暂停"), "pause_resume", 0)
        self.pause_resume_button.clicked.connect(self.pause_or_resume_tasks)
        self.pause_resume_button.button.setMinimumSize(90, 70)
        self.pause_resume_button.setVisible(False)
        scale_factor = QApplication.primaryScreen().logicalDotsPerInch() / 96  # Windows 标准 DPI 是 96
        font_size = min(14, int(14 / scale_factor))
        font = self.link_start_button.button.font()
        font.setPointSize(font_size)
        self.link_start_button.button.setFont(font)
        self.pause_resume_button.button.setFont(font)

    def __init_layout(self):
        self.hbox_layout.addWidget(self.task_panel, stretch=1)
        self.hbox_layout.addSpacing(Spacing.S)
        self.hbox_layout.addWidget(self.then)
        self.hbox_layout.addWidget(self.after_completion_selector)
        self.action_button_layout = QHBoxLayout()
        self.action_button_layout.addWidget(self.link_start_button)
        self.action_button_layout.addWidget(self.pause_resume_button)
        self.hbox_layout.addLayout(self.action_button_layout)

    def stop_AALC(self):
        log.debug("即将关闭AALC")
        try:
            self.after_completion_selector._hide_editor()
        except Exception:
            pass
        sys.exit(0)

    def manual_plan(self) -> RunPlan:
        return RunPlan.from_queue(
            cfg.config.task_queue,
            self.after_completion_selector.once_after_completion(),
            source="manual",
        )

    def check_setting(self, plan: RunPlan):
        # 检测是否有未保存的镜牢队伍设置
        if self.parent().parent().findChild(TeamSettingCard):
            list(self.parent().parent().parent().pivot.items.values())[-1].click()
            mediator.save_warning.emit()
            return False

        if any(isinstance(task, MirrorTask) for task in plan.tasks):
            refresh_auto_hard_mirror()
            if sum(1 for team in cfg.teams_be_select if team) != cfg.teams_be_select_num:
                cfg.normalize_and_sync_team_state()
            cfg.flush()
            if cfg.auto_hard_mirror and cfg.hard_mirror_chance > 0:
                log.debug(f"自动困牢启用中，剩余次数：{cfg.hard_mirror_chance}")

        selected_teams = {
            index + 1: cfg.config.teams[f"{index + 1}"] for index, on in enumerate(cfg.teams_be_select) if on
        }
        problem = plan_problem(
            plan,
            selected_teams,
            auto_hard_mirror=cfg.auto_hard_mirror,
            hard_mirror_chance=cfg.hard_mirror_chance,
        )
        if problem is None:
            return True
        if problem.kind == "no_tasks":
            mediator.tasks_warning.emit()
        else:
            mediator.warning.emit(self._problem_text(problem))
        return False

    def _problem_text(self, problem: Problem) -> str:
        if problem.kind == "no_team":
            return self.tr("没有启用任何队伍，请选择一个队伍进行镜牢任务")
        if problem.kind == "team_without_sinners":
            return self.tr("存在未配置角色选择的队伍：TEAM_{0}").format(problem.team)
        if problem.kind == "no_team_for_hard":
            return self.tr("启用了困牢，但是无可用于困牢的队伍")
        return self.tr("启用了普牢，但是无可用于普牢的队伍")

    def start_and_stop_tasks(self, plan: RunPlan | None = None):
        current_text = self.link_start_button.get_text()
        if current_text == "Link Start!":
            tools_interface = getattr(self.window(), "tools_interface", None)
            if tools_interface is not None and tools_interface.schemacraft_running():
                log.warning("图式构筑正在运行，请先停止后再启动主任务")
                return
            if not isinstance(plan, RunPlan):
                plan = self.manual_plan()
            if self.check_setting(plan) is False:
                self._clear_running_schedule()
                return
            self._running_plan = plan
            self.link_start_button.set_text("S t o p !")
            self.sync_pause_resume_button()
            self._disable_setting(self.parent())
            self.set_editing_locked(True)
            self.create_and_start_script(plan)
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
            thread_was_running = self.my_script is not None and self.my_script.isRunning()
            self.stop_script()
            if thread_was_running:
                auto.clear_img_cache()
            mediator.mirror_bar_kill_signal.emit()
            self._after_run_ui_reset()

    def plan_from_request(self, request) -> RunPlan | None:
        plan, schedule_id = plan_for_request(
            request,
            cfg.config.task_queue,
            cfg.config,
            self.after_completion_selector.once_after_completion(),
        )
        if plan is None:
            log.error(f"找不到定时任务 {request.schedule_id}，本次启动已跳过")
            return None
        if schedule_id is not None and plan.after_completion is not None:
            label = self.after_completion_selector.legacy_schedule_label(schedule_id)
            self.after_completion_selector.show_run(label, plan.after_completion)
        elif request is not None and request.after_completion is not None:
            self.after_completion_selector.show_run(None, request.after_completion)
        return plan

    def start_tasks_from_command(self, request=None):
        """Start a command/scheduled task without toggling a running task to stop."""
        if self.my_script is not None and self.my_script.isRunning():
            log.warning("收到命令行或定时启动请求，但已有脚本正在运行，本次启动请求已安全跳过")
            return
        if self.link_start_button.get_text() != "Link Start!":
            log.warning("启动按钮状态与脚本线程不一致，已恢复为空闲状态后继续定时启动")
            self._on_script_finished()
        plan = self.plan_from_request(request)
        if plan is None:
            return
        self.start_and_stop_tasks(plan)

    def _clear_running_schedule(self):
        self._running_plan = None
        self.after_completion_selector.clear_run()

    def _after_run_ui_reset(self):
        # 集中收口运行结束后的列表/store 解锁与 override 清理，须在 _enable_setting 之后调用
        self._clear_running_schedule()
        self.task_model.set_running_id("")
        self.set_editing_locked(False)

    def _on_task_item_started(self, task_id: str) -> None:
        if self._running_plan is not None and self._running_plan.source == "manual":
            self.task_model.set_running_id(task_id)
        else:
            self.task_model.set_running_id("")

    def _on_script_finished(self):
        # 自然结束只做 UI 收尾；不要复用“手动停止”入口，否则会重复触发窗口清理。
        log.debug("脚本自然结束，执行 UI 收尾，不再重复重置游戏窗口")
        self.link_start_button.set_text("Link Start!")
        self._enable_setting(self.parent())
        self.reset_pause_resume_button()
        mediator.refresh_teams_order.emit()
        mediator.mirror_bar_kill_signal.emit()
        self._after_run_ui_reset()

    def _disable_setting(self, parent):
        for child in parent.children():
            # 跳过非 QWidget 类型的子对象（如信号、槽等）
            if not isinstance(child, QWidget):
                continue
            if child.objectName() in ("link_start", "pause_resume"):
                continue
            # 检查是否为目标控件类型
            if isinstance(
                child,
                (
                    ToSettingButton,
                    CheckBox,
                    PushButton,
                    ComboBox,
                    SpinBox,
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
            # 检查是否为目标控件类型
            if isinstance(
                child,
                (
                    ToSettingButton,
                    CheckBox,
                    PushButton,
                    ComboBox,
                    SpinBox,
                    TransparentToolButton,
                ),
            ):
                child.setEnabled(True)
            else:
                # 递归处理子部件的子部件（如布局中的嵌套控件）
                self._enable_setting(child)

    def create_and_start_script(self, plan: RunPlan):
        try:
            msg = "开始进行所有任务"
            log.info(msg)
            ui_log_dispatcher.clear()
            self.my_script = my_script_task(plan)
            self.my_script.daemon = True
            self.my_script.finished.connect(mediator.script_finished.emit)
            self.my_script.start()
        except Exception as e:
            log.error(f"启动脚本失败: {e}")
            self.link_start_button.set_text("Link Start!")
            self._enable_setting(self.parent())
            self.reset_pause_resume_button()
            self._after_run_ui_reset()

    def stop_script(self):
        if self.my_script and self.my_script.isRunning():
            log.debug("正在终止脚本线程...")
            self.my_script.terminate()  # 终止线程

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
        self.pause_resume_button.set_text(self.tr("继续" if paused else "暂停"))
        self.pause_resume_button.setVisible(True)

    def reset_pause_resume_button(self):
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
        mediator.task_item_started.connect(self._on_task_item_started)

    def retranslateUi(self):
        self.task_panel.retranslateUi()
        self.resonate_with_Ahab.retranslateUi()
        self.then.retranslateUi()
        self.after_completion_selector.retranslateUi()
        self.sync_pause_resume_button()


# 中间栏宽两个顶部 Tab，按 1/8 个 Tab 分成三列，中间一列 1.25 个 Tab 宽。常规/高级切换和设置页放在中间一列，
# 镜牢页一行放的控件多，横跨三列
_COLUMN_EIGHTHS = (3, 10, 3)


class FarmingInterfaceCenter(QWidget):
    taskChanged = Signal()

    def __init__(self, can_edit: Callable[[], bool] | None = None, parent=None):
        super().__init__(parent=parent)
        self._can_edit = can_edit

        self.setObjectName("FarmingInterfaceCenter")
        self.__init_widget()
        self.__init_card()
        self.__init_layout()

        LanguageManager().register_component(self)

    def __init_widget(self):
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(0)
        # 和镜牢页列表下面几个控件之间的间距一致
        self.grid.setVerticalSpacing(Spacing.M)
        for column, eighths in enumerate(_COLUMN_EIGHTHS):
            self.grid.setColumnStretch(column, eighths)
        self.grid.setRowStretch(0, 1)

        self.setting_page = PopUpAniStackedWidget(self)
        self.pivot_stack = QStackedWidget(self)

    def __init_card(self):
        self.set_windows = PageSetWindows(self)
        self._stores = {
            "daily": ModelStore(self, can_edit=self._can_edit),
            "reward": ModelStore(self, can_edit=self._can_edit),
            "enkephalin": ModelStore(self, can_edit=self._can_edit),
            "mirror": ModelStore(self, can_edit=self._can_edit),
        }
        self.daily_task = PageDailyTask(store=self._stores["daily"], parent=self)
        self.get_reward = PageGetPrize(store=self._stores["reward"], parent=self)
        self.buy_enkephalin = PageLunacyToEnkephalin(store=self._stores["enkephalin"], parent=self)
        self.mirror = PageMirror(store=self._stores["mirror"], parent=self)
        self.task_pages = {
            "daily": self.daily_task,
            "reward": self.get_reward,
            "enkephalin": self.buy_enkephalin,
            "mirror": self.mirror,
        }
        for store in self._stores.values():
            store.changed.connect(self._emit_task_changed)

    def _emit_task_changed(self, _field: str) -> None:
        self.taskChanged.emit()

    def set_read_only(self, read_only: bool) -> None:
        for store in self._stores.values():
            store.set_read_only(read_only)
        for page in self.task_pages.values():
            page.refresh_dependencies()

    def __init_layout(self):
        self.setting_page.addWidget(self.set_windows)
        for page in self.task_pages.values():
            self.setting_page.addWidget(page)
        for page in (self.set_windows, *self.task_pages.values()):
            self.pivot_stack.addWidget(page.pivot)
        self.setting_page.currentChanged.connect(self.pivot_stack.setCurrentIndex)
        pivot_row = QVBoxLayout()
        left, _, right, _ = PageCard.CONTENT_MARGINS
        pivot_row.setContentsMargins(left, 0, right, 0)
        pivot_row.addWidget(self.pivot_stack)
        self.grid.addLayout(pivot_row, 1, 1)
        self.setting_page.currentChanged.connect(self._fit_page_columns)
        self._fit_page_columns()

    def _fit_page_columns(self):
        current = self.setting_page.currentWidget()
        pages = [self.setting_page.widget(i) for i in range(self.setting_page.count())]
        # QStackedWidget 的最小宽取所有页里最大的；镜牢页不显示时不算它，否则会把中间一列撑宽
        policy = self.mirror.sizePolicy()
        policy.setHorizontalPolicy(
            QSizePolicy.Policy.Preferred if current is self.mirror else QSizePolicy.Policy.Ignored
        )
        self.mirror.setSizePolicy(policy)
        # 窗口窄到放不下时，中间一列按最宽的非镜牢页放宽；切到镜牢页也保持这个宽度，常规/高级切换才不变宽窄
        widest = max(page.minimumSizeHint().width() for page in pages if page is not self.mirror)
        self.grid.setColumnMinimumWidth(1, widest)
        self.grid.removeWidget(self.setting_page)
        if current is self.mirror:
            self.grid.addWidget(self.setting_page, 0, 0, 1, len(_COLUMN_EIGHTHS))
        else:
            self.grid.addWidget(self.setting_page, 0, 1)

    def show_item(self, item_id: str) -> None:
        page = self.set_windows
        if item_id != WINDOW_SETTINGS_ID:
            task = next((t for t in cfg.config.task_queue if t.id == item_id), None)
            if task is not None:
                page = self.task_pages[task.type]
                self._stores[task.type].bind(task)
            else:
                item_id = WINDOW_SETTINGS_ID
        if self.setting_page.currentWidget() is not page:
            self.setting_page.setCurrentWidget(page)
        if cfg.last_selected_task != item_id:
            cfg.set_value("last_selected_task", item_id)

    def retranslateUi(self):
        self.set_windows.retranslateUi()
        for page in self.task_pages.values():
            page.retranslateUi()
        self._fit_page_columns()


class FarmingInterfaceRight(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent=parent)

        self.__init_widget()
        self.__init_card()
        self.__init_layout()

        self._apply_theme_style()
        self._connect_log_stream()
        self._bootstrap_log_history()

        LanguageManager().register_component(self)
        self.retranslateUi()

    def __init_widget(self):
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)

    def __init_card(self):
        self.scroll_log_edit = PlainTextEdit()
        self.scroll_log_edit.setReadOnly(True)
        self.scroll_log_edit.setMaximumBlockCount(ui_log_dispatcher.max_lines)

    def _apply_theme_style(self):
        setCustomStyleSheet(self.scroll_log_edit, *render_qss_pair(_LOG_TEXT_EDIT_QSS))
        self.scroll_log_edit.layer.hide()  # 隐藏指示线

    def __init_layout(self):
        self.main_layout.addWidget(self.scroll_log_edit)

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

    def retranslateUi(self):
        self.scroll_log_edit.setPlaceholderText(self.tr("任务开始后，日志显示在这里"))


if __name__ == "__main__":
    app = QApplication(sys.argv)
    w = FarmingInterface()
    w.show()
    app.exec()
