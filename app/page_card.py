import os

from markdown_it import MarkdownIt
from mdit_py_plugins.anchors import anchors_plugin
from PySide6.QtCore import QT_TRANSLATE_NOOP, QCoreApplication, Qt, QUrl
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QImage,
    QPainter,
    QTextDocument,
)
from PySide6.QtWidgets import QFileDialog, QFrame, QHBoxLayout, QVBoxLayout, QWidget
from qfluentwidgets import (
    Action,
    CaptionLabel,
    InfoBar,
    InfoBarPosition,
    MessageBox,
    PopUpAniStackedWidget,
    RoundMenu,
    ScrollArea,
    SmoothMode,
    TextBrowser,
    TransparentToolButton,
    isDarkTheme,
    qconfig,
    setCustomStyleSheet,
)
from qfluentwidgets import FluentIcon as FIF

from app import (
    all_teams,
    coutinuous_times,
    mediator,
    set_lunacy_to_enkephalin_options,
    set_reduce_miscontact_options,
    set_win_position_options,
    set_win_size_options,
    team_toggle_button_group,
)
from app.base_combination import (
    CheckBoxWithComboBox,
    LabelWithComboBox,
    LabelWithSpinBox,
    MirrorSpinBox,
    MirrorTeamCombination,
    TextProgressBar,
)
from app.base_tools import BaseCheckBox, BaseComboBox
from app.common.ui_config import get_theme_aware_text_browser_qss
from app.common.value_store import ValueStore
from app.language_manager import LanguageManager
from app.widget.custom_segmented_widget import CustomSegmentedWidget
from module.config import TeamSetting, cfg, theme_list
from module.config.team_import_export import apply_team_settings, import_team_settings
from module.help_links import OpenExternal, ScrollTo, ShowDoc, resolve_help_link
from module.logger import log
from utils.repo_info import REPO_URL

from .markdown_it_imgdiv import imgdiv_plugin, render_div_close, render_div_open

GLOBAL_HINT = QT_TRANSLATE_NOOP("TaskPage", "以下设置对所有任务生效")


class GlobalHint(CaptionLabel):
    def __init__(self, text: str = GLOBAL_HINT, parent=None):
        super().__init__(parent)
        self.source_text = text
        self.setContentsMargins(4, 12, 0, 2)
        self.setTextColor("#7a7a7a", "#a0a0a0")
        self.retranslateUi()

    def retranslateUi(self):
        self.setText(QCoreApplication.translate("TaskPage", self.source_text))


class PageCard(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent=parent)

        self.card_layout = QVBoxLayout(self)
        self.all_page = PopUpAniStackedWidget(self)

        self.page_general = QWidget()
        self.page_advanced = QWidget()
        self.vbox_general = QVBoxLayout(self.page_general)
        self.vbox_advanced = QVBoxLayout(self.page_advanced)

        self.scroll_general = ScrollArea(self)
        self.scroll_general.setWidgetResizable(True)
        self.scroll_advanced = ScrollArea(self)
        self.scroll_advanced.setWidgetResizable(True)

        self.set_pivot()

        self.scroll_general.setWidget(self.page_general)
        self.scroll_general.setObjectName("general")
        self.scroll_advanced.setWidget(self.page_advanced)
        self.scroll_advanced.setObjectName("advanced")

        self.all_page.addWidget(self.scroll_general, deltaX=-76, deltaY=0)
        self.all_page.addWidget(self.scroll_advanced, deltaX=76, deltaY=0)

        self.card_layout.addWidget(self.all_page)
        self.card_layout.addWidget(self.pivot)

        self.scroll_general.enableTransparentBackground()
        self.scroll_advanced.enableTransparentBackground()

        self.__init_widget()

    def set_pivot(self):
        self.pivot = CustomSegmentedWidget(self)
        self.pivot.setFixedHeight(36)

        self.pivot.addItem("general", "常规设置")
        self.pivot.addItem("advanced", "高级设置")
        self.pivot.setCurrentItem("general")
        self.pivot.currentItemChanged.connect(lambda k: self.all_page.setCurrentWidget(self.findChild(QWidget, k)))

    def __init_widget(self):
        self.card_layout.setAlignment(Qt.AlignTop)
        self.vbox_general.setAlignment(Qt.AlignTop)
        self.vbox_advanced.setAlignment(Qt.AlignTop)

    def retranslateUi(self):
        self.pivot.setItemText("general", QCoreApplication.translate("PageCard", "常规设置"))
        self.pivot.setItemText("advanced", QCoreApplication.translate("PageCard", "高级设置"))

    @classmethod
    def tr(cls, text):
        return QCoreApplication.translate(cls.__name__, text)


class PageSetWindows(PageCard):
    def __init__(self, parent=None):
        super().__init__(parent=parent)

        self.__init_card()
        self.__init_layout()
        self.setObjectName("page_set_windows")

    def __init_card(self):
        self.win_size = LabelWithComboBox(
            QT_TRANSLATE_NOOP("LabelWithComboBox", "窗口分辨率"),
            "set_win_size",
            set_win_size_options,
        )
        self.win_position = LabelWithComboBox(
            QT_TRANSLATE_NOOP("LabelWithComboBox", "窗口位置"),
            "set_win_position",
            set_win_position_options,
        )
        self.recovery_window = LabelWithComboBox(
            QT_TRANSLATE_NOOP("LabelWithComboBox", "结束后恢复窗口"),
            "set_reduce_miscontact",
            set_reduce_miscontact_options,
        )
        self.screenshot_interval = LabelWithSpinBox(
            QT_TRANSLATE_NOOP("LabelWithSpinBox", "截图间隔"),
            "screenshot_interval",
            double=True,
        )
        self.mouse_action_interval = LabelWithSpinBox(
            QT_TRANSLATE_NOOP("LabelWithSpinBox", "鼠标活动间隔"),
            "mouse_action_interval",
            double=True,
        )
        self.mouse_down_duration = LabelWithSpinBox(
            QT_TRANSLATE_NOOP("LabelWithSpinBox", "鼠标按下持续时间"),
            "mouse_down_duration",
            double=True,
            tips=QT_TRANSLATE_NOOP(
                "LabelWithSpinBox", "仅在使用异步方法进行鼠标输入时生效，单位为秒，每次鼠标按下都会增加对应的延迟"
            ),
        )
        self.use_post_message = LabelWithComboBox(
            QT_TRANSLATE_NOOP("LabelWithComboBox", "使用异步方法进行键鼠输入"),
            "use_post_message",
            {QT_TRANSLATE_NOOP("BaseComboBox", "否 (默认)"): False, QT_TRANSLATE_NOOP("BaseComboBox", "是"): True},
            tips=QT_TRANSLATE_NOOP("LabelWithComboBox", "提高点击速度，但是对硬件与网络有一定需求，否则可能出现漏点"),
        )

    def __init_layout(self):
        self.vbox_general.addWidget(self.win_size)
        self.vbox_general.addWidget(self.win_position)
        self.vbox_general.addWidget(self.recovery_window)

        self.vbox_advanced.addWidget(self.screenshot_interval)
        self.vbox_advanced.addWidget(self.mouse_action_interval)
        self.vbox_advanced.addWidget(self.mouse_down_duration)
        self.vbox_advanced.addWidget(self.use_post_message)

    def retranslateUi(self):
        self.win_size.retranslateUi()
        self.win_position.retranslateUi()
        self.recovery_window.retranslateUi()
        self.screenshot_interval.retranslateUi()
        self.mouse_action_interval.retranslateUi()
        self.mouse_down_duration.retranslateUi()
        self.use_post_message.retranslateUi()

        super().retranslateUi()


class PageDailyTask(PageCard):
    def __init__(self, store: ValueStore = cfg, parent=None):
        super().__init__(parent=parent)
        self.store = store
        self._dependencies: list[tuple[BaseCheckBox, list[QWidget]]] = []

        self.__init_card()
        self.__init_layout()
        self._connect_store()
        self.setObjectName("page_daily_task")

    def __init_card(self):
        self.EXP_count = LabelWithSpinBox(
            QT_TRANSLATE_NOOP("LabelWithSpinBox", "经验本次数"),
            "exp_count",
            min_value=0,
            min_step=1,
            store=self.store,
        )
        self.thread_count = LabelWithSpinBox(
            QT_TRANSLATE_NOOP("LabelWithSpinBox", "纽本次数"),
            "thread_count",
            min_value=0,
            min_step=1,
            store=self.store,
        )
        self.team_select = LabelWithComboBox(
            QT_TRANSLATE_NOOP("LabelWithComboBox", "使用编队"), "team", all_teams, store=self.store
        )

        self.coutinuous_combat = CheckBoxWithComboBox(
            "continuous_combat",
            QT_TRANSLATE_NOOP("CheckBoxWithComboBox", "使用连续作战"),
            None,
            "continuous_combat_max",
            tips=QT_TRANSLATE_NOOP("BaseCheckBox", "勾选后将使用连续作战模式，设置的值为最大连续作战场次"),
            store=self.store,
        )
        self.coutinuous_combat.box.setFixedWidth(200)
        self.coutinuous_combat.combo_box.setFixedWidth(100)
        self.coutinuous_combat.add_items(coutinuous_times, BaseComboBox.times_text)

        self.targeted_teaming_EXP = BaseCheckBox(
            "exp_targeted",
            None,
            QT_TRANSLATE_NOOP("BaseCheckBox", "经验本针对性配队"),
            center=False,
            store=self.store,
        )
        self.EXP_day_1_2 = LabelWithComboBox(
            QT_TRANSLATE_NOOP("LabelWithComboBox", "周一、周二（斩击）"),
            "exp_team_1_2",
            all_teams,
            store=self.store,
        )
        self.EXP_day_3_4 = LabelWithComboBox(
            QT_TRANSLATE_NOOP("LabelWithComboBox", "周三、周四（突刺）"),
            "exp_team_3_4",
            all_teams,
            store=self.store,
        )
        self.EXP_day_5_6 = LabelWithComboBox(
            QT_TRANSLATE_NOOP("LabelWithComboBox", "周五、周六（打击）"),
            "exp_team_5_6",
            all_teams,
            store=self.store,
        )
        self.EXP_day_7 = LabelWithComboBox(
            QT_TRANSLATE_NOOP("LabelWithComboBox", "周日"), "exp_team_7", all_teams, store=self.store
        )
        self.targeted_teaming_thread = BaseCheckBox(
            "thread_targeted",
            None,
            QT_TRANSLATE_NOOP("BaseCheckBox", "纽本针对性配队"),
            center=False,
            store=self.store,
        )
        self.thread_day_1 = LabelWithComboBox(
            QT_TRANSLATE_NOOP("LabelWithComboBox", "纽本周一（色欲）"),
            "thread_team_1",
            all_teams,
            store=self.store,
        )
        self.thread_day_2 = LabelWithComboBox(
            QT_TRANSLATE_NOOP("LabelWithComboBox", "纽本周二（怠惰）"),
            "thread_team_2",
            all_teams,
            store=self.store,
        )
        self.thread_day_3 = LabelWithComboBox(
            QT_TRANSLATE_NOOP("LabelWithComboBox", "纽本周三（暴食）"),
            "thread_team_3",
            all_teams,
            store=self.store,
        )
        self.thread_day_4 = LabelWithComboBox(
            QT_TRANSLATE_NOOP("LabelWithComboBox", "纽本周四（忧郁）"),
            "thread_team_4",
            all_teams,
            store=self.store,
        )
        self.thread_day_5 = LabelWithComboBox(
            QT_TRANSLATE_NOOP("LabelWithComboBox", "纽本周五（傲慢）"),
            "thread_team_5",
            all_teams,
            store=self.store,
        )
        self.thread_day_6 = LabelWithComboBox(
            QT_TRANSLATE_NOOP("LabelWithComboBox", "纽本周六（嫉妒）"),
            "thread_team_6",
            all_teams,
            store=self.store,
        )
        self.thread_day_7 = LabelWithComboBox(
            QT_TRANSLATE_NOOP("LabelWithComboBox", "纽本周日（暴怒）"),
            "thread_team_7",
            all_teams,
            store=self.store,
        )

        self._dependencies = [
            (self.targeted_teaming_EXP, [self.EXP_day_1_2, self.EXP_day_3_4, self.EXP_day_5_6, self.EXP_day_7]),
            (
                self.targeted_teaming_thread,
                [
                    self.thread_day_1,
                    self.thread_day_2,
                    self.thread_day_3,
                    self.thread_day_4,
                    self.thread_day_5,
                    self.thread_day_6,
                    self.thread_day_7,
                ],
            ),
        ]
        for controller, _ in self._dependencies:
            controller.check_box.toggled.connect(self.refresh_dependencies)

    def _connect_store(self):
        for sig_name in ("rebound", "changed", "readOnlyChanged"):
            sig = getattr(self.store, sig_name, None)
            if sig is not None:
                sig.connect(self.refresh_dependencies)
        self.refresh_dependencies()

    def refresh_dependencies(self, *_args):
        read_only = bool(getattr(self.store, "is_read_only", False))
        for controller, dependents in self._dependencies:
            enabled = controller.check_box.isChecked() and not read_only
            for widget in dependents:
                widget.setEnabled(enabled)

    def __init_layout(self):
        self.vbox_general.addWidget(self.EXP_count)
        self.vbox_general.addWidget(self.thread_count)
        self.vbox_general.addWidget(self.team_select)
        self.vbox_general.addWidget(self.coutinuous_combat)

        self.vbox_advanced.addWidget(self.targeted_teaming_EXP)
        self.vbox_advanced.addWidget(self.EXP_day_1_2)
        self.vbox_advanced.addWidget(self.EXP_day_3_4)
        self.vbox_advanced.addWidget(self.EXP_day_5_6)
        self.vbox_advanced.addWidget(self.EXP_day_7)
        self.vbox_advanced.addSpacing(30)
        self.vbox_advanced.addWidget(self.targeted_teaming_thread)
        self.vbox_advanced.addWidget(self.thread_day_1)
        self.vbox_advanced.addWidget(self.thread_day_2)
        self.vbox_advanced.addWidget(self.thread_day_3)
        self.vbox_advanced.addWidget(self.thread_day_4)
        self.vbox_advanced.addWidget(self.thread_day_5)
        self.vbox_advanced.addWidget(self.thread_day_6)
        self.vbox_advanced.addWidget(self.thread_day_7)

    def retranslateUi(self):
        self.EXP_count.retranslateUi()
        self.thread_count.retranslateUi()
        self.team_select.retranslateUi()
        self.coutinuous_combat.retranslateUi()
        self.targeted_teaming_EXP.retranslateUi()
        self.targeted_teaming_thread.retranslateUi()

        for i in range(1, 8):
            thread = getattr(self, f"thread_day_{i}")
            thread.retranslateUi()
            if i % 2 == 0:
                Exp = getattr(self, f"EXP_day_{i - 1}_{i}")
                Exp.retranslateUi()

        self.EXP_day_7.retranslateUi()

        super().retranslateUi()


class PageGetPrize(PageCard):
    def __init__(self, store: ValueStore = cfg, parent=None):
        super().__init__(parent=parent)
        self.store = store

        self.__init_card()
        self.__init_layout()
        self.setObjectName("page_get_prize")

    def __init_card(self):
        self.claim_mission_rewards = BaseCheckBox(
            "missions", None, QT_TRANSLATE_NOOP("BaseCheckBox", "日常/周常"), center=False, store=self.store
        )
        self.claim_battle_pass_rewards = BaseCheckBox(
            "battle_pass", None, QT_TRANSLATE_NOOP("BaseCheckBox", "通行证奖励"), center=False, store=self.store
        )
        self.claim_mail_rewards = BaseCheckBox(
            "mail", None, QT_TRANSLATE_NOOP("BaseCheckBox", "邮件"), center=False, store=self.store
        )

    def __init_layout(self):
        self.vbox_general.addWidget(self.claim_mission_rewards)
        self.vbox_general.addWidget(self.claim_battle_pass_rewards)
        self.vbox_general.addWidget(self.claim_mail_rewards)

    def refresh_dependencies(self, *_args):
        pass

    def retranslateUi(self):
        self.claim_mission_rewards.retranslateUi()
        self.claim_battle_pass_rewards.retranslateUi()
        self.claim_mail_rewards.retranslateUi()
        super().retranslateUi()


class PageLunacyToEnkephalin(PageCard):
    def __init__(self, store: ValueStore = cfg, parent=None):
        super().__init__(parent=parent)
        self.store = store

        self.__init_card()
        self.__init_layout()
        self.setObjectName("page_lunacy_to_enkephalin")

    def __init_card(self):
        self.set_lunacy_to_enkephalin = LabelWithComboBox(
            QT_TRANSLATE_NOOP("LabelWithComboBox", "狂气换体"),
            "lunacy_times",
            set_lunacy_to_enkephalin_options,
            store=self.store,
        )

        self.Dr_Grandet_mode = BaseCheckBox(
            "dr_grandet",
            None,
            QT_TRANSLATE_NOOP("BaseCheckBox", "葛朗台模式"),
            center=False,
            store=self.store,
        )

        self.global_hint = GlobalHint()
        self.skip_enkephalin = BaseCheckBox(
            "skip_enkephalin",
            None,
            QT_TRANSLATE_NOOP("BaseCheckBox", "不自动兑换脑啡肽 (?)"),
            tips=QT_TRANSLATE_NOOP("BaseCheckBox", "勾选后除狂气换体以外不执行兑换脑啡肽的操作"),
            center=False,
        )

    def __init_layout(self):
        self.vbox_general.addWidget(self.set_lunacy_to_enkephalin)

        self.vbox_advanced.addWidget(self.Dr_Grandet_mode)
        self.vbox_advanced.addWidget(self.global_hint)
        self.vbox_advanced.addWidget(self.skip_enkephalin)

    def refresh_dependencies(self, *_args):
        pass

    def retranslateUi(self):
        self.set_lunacy_to_enkephalin.retranslateUi()
        self.Dr_Grandet_mode.retranslateUi()
        self.global_hint.retranslateUi()
        self.skip_enkephalin.retranslateUi()
        super().retranslateUi()


class PageMirror(PageCard):
    def __init__(self, store: ValueStore = cfg, parent=None):
        super().__init__(parent=parent)
        self.store = store
        self._bar_hard = False

        self.setObjectName("page_mirror")
        self.__init_card()
        self.__init_layout()
        self._connect_store()

        self.get_setting()
        self.refresh()
        self.bar = None
        self.bar_layout = None
        self.connect_mediator()
        self.retranslateUi()

    def __init_card(self):
        self.team = MirrorTeamCombination(
            1,
            "the_team_1",
            QT_TRANSLATE_NOOP("MirrorTeamCombination", "编队1"),
            None,
            "team1_setting",
        )

        self.mirror_count = MirrorSpinBox(
            QT_TRANSLATE_NOOP("MirrorSpinBox", "坐牢次数"), "count", store=self.store
        )

        self.add_team = QHBoxLayout()
        self.add_team_button = TransparentToolButton(FIF.ADD, None)
        self.add_team_button.setMinimumWidth(200)
        self.add_team_button.clicked.connect(self.show_team_creation_menu)

        self.hard_mirror = BaseCheckBox(
            "hard_mirror",
            None,
            QT_TRANSLATE_NOOP("BaseCheckBox", "使用困难镜牢*"),
            center=False,
            tips=QT_TRANSLATE_NOOP(
                "BaseCheckBox",
                "仅本次运行期间有效，重启AALC后失效\n右键可设置为永久生效\n开启自动困牢时，有剩余困牢次数就会打困牢",
            ),
            temporary=True,
            store=self.store,
        )
        self.no_weekly_bonuses = BaseCheckBox(
            "no_weekly_bonuses",
            None,
            QT_TRANSLATE_NOOP("BaseCheckBox", "不使用每周加成*"),
            center=False,
            tips=QT_TRANSLATE_NOOP(
                "BaseCheckBox",
                "仅本次运行期间有效，重启AALC后失效\n右键可设置为永久生效",
            ),
            temporary=True,
            store=self.store,
        )
        self.floor_3_exit = BaseCheckBox(
            "floor_3_exit",
            None,
            QT_TRANSLATE_NOOP("BaseCheckBox", "只打三层"),
            center=False,
            store=self.store,
        )
        self.infinite_dungeons = BaseCheckBox(
            "infinite",
            None,
            QT_TRANSLATE_NOOP("BaseCheckBox", "无限坐牢"),
            center=False,
            store=self.store,
        )
        self.save_rewards = BaseCheckBox(
            "save_rewards",
            None,
            QT_TRANSLATE_NOOP("BaseCheckBox", "保存困牢奖励"),
            tips=QT_TRANSLATE_NOOP("BaseCheckBox", "仅在进行困难镜牢时生效，普通难度不生效"),
            center=False,
            store=self.store,
        )
        self.hard_mirror_single_bonuses = BaseCheckBox(
            "hard_single_bonuses",
            None,
            QT_TRANSLATE_NOOP("BaseCheckBox", "困牢单次加成"),
            center=False,
            store=self.store,
        )
        self.select_event_pack = BaseCheckBox(
            "select_event_pack",
            None,
            QT_TRANSLATE_NOOP("BaseCheckBox", "第五层选择（最左边）活动卡包"),
            center=False,
            store=self.store,
        )
        self.skip_event_pack = BaseCheckBox(
            "skip_event_pack",
            None,
            QT_TRANSLATE_NOOP("BaseCheckBox", "第五层跳过（最左边）活动卡包"),
            center=False,
            store=self.store,
        )
        self.re_claim_rewards = BaseCheckBox(
            "re_claim_rewards",
            None,
            QT_TRANSLATE_NOOP("BaseCheckBox", "再次领取奖励"),
            center=False,
            store=self.store,
        )
        self.re_claim_missions = BaseCheckBox(
            "re_claim.missions",
            None,
            QT_TRANSLATE_NOOP("BaseCheckBox", "日常/周常"),
            center=False,
            store=self.store,
        )
        self.re_claim_battle_pass = BaseCheckBox(
            "re_claim.battle_pass",
            None,
            QT_TRANSLATE_NOOP("BaseCheckBox", "通行证奖励"),
            center=False,
            store=self.store,
        )
        self.re_claim_mail = BaseCheckBox(
            "re_claim.mail",
            None,
            QT_TRANSLATE_NOOP("BaseCheckBox", "邮件"),
            center=False,
            store=self.store,
        )
        self._re_claim_parts = [self.re_claim_missions, self.re_claim_battle_pass, self.re_claim_mail]
        for part in self._re_claim_parts:
            part.hBoxLayout.setContentsMargins(28, 0, 0, 0)
        self.re_claim_rewards.check_box.toggled.connect(self.refresh_dependencies)

        self.not_skip_whitegossypium = BaseCheckBox(
            "not_skip_whitegossypium",
            None,
            QT_TRANSLATE_NOOP("BaseCheckBox", "不跳过白棉花"),
            center=False,
            store=self.store,
        )
        self.fight_to_last_man = BaseCheckBox(
            "fight_to_last_man",
            None,
            QT_TRANSLATE_NOOP("BaseCheckBox", "战斗直到全灭"),
            center=False,
            store=self.store,
        )
        self.global_hint = GlobalHint()
        self.mirror_keyboard_navigation = BaseCheckBox(
            "mirror_keyboard_navigation",
            None,
            QT_TRANSLATE_NOOP("BaseCheckBox", "使用键盘进行镜牢寻路"),
            center=False,
        )
        self.mirror_keyboard_simple_pathfinding = BaseCheckBox(
            "mirror_keyboard_simple_pathfinding",
            None,
            QT_TRANSLATE_NOOP("BaseCheckBox", "简单键盘寻路（始终按↑键，避免鼠标拖动）"),
            center=False,
        )

        self.mirror_keyboard_navigation.check_box.toggled.connect(
            self._on_keyboard_navigation_toggled
        )
        self._on_keyboard_navigation_toggled(cfg.mirror_keyboard_navigation)

    def _connect_store(self):
        for sig_name in ("rebound", "changed", "readOnlyChanged"):
            sig = getattr(self.store, sig_name, None)
            if sig is not None:
                sig.connect(self.refresh_dependencies)
        self.refresh_dependencies()

    def refresh_dependencies(self, *_args):
        read_only = bool(getattr(self.store, "is_read_only", False))
        re_claim_enabled = self.re_claim_rewards.check_box.isChecked() and not read_only
        for part in self._re_claim_parts:
            part.setEnabled(re_claim_enabled)
        self.mirror_keyboard_simple_pathfinding.set_box_enabled(
            self.mirror_keyboard_navigation.check_box.isChecked() and not read_only
        )

    def _on_keyboard_navigation_toggled(self, checked: bool):
        if not checked and cfg.mirror_keyboard_simple_pathfinding:
            self.mirror_keyboard_simple_pathfinding.set_check_false()
        read_only = bool(getattr(self.store, "is_read_only", False))
        self.mirror_keyboard_simple_pathfinding.set_box_enabled(checked and not read_only)

    def __init_layout(self):
        self.vbox_general.addWidget(self.team)

        self.add_team.addWidget(self.add_team_button)
        self.vbox_general.addLayout(self.add_team)

        self.vbox_advanced.addWidget(self.hard_mirror)
        self.vbox_advanced.addWidget(self.no_weekly_bonuses)
        self.vbox_advanced.addWidget(self.floor_3_exit)
        self.vbox_advanced.addWidget(self.infinite_dungeons)
        self.vbox_advanced.addWidget(self.save_rewards)
        self.vbox_advanced.addWidget(self.hard_mirror_single_bonuses)
        self.vbox_advanced.addWidget(self.select_event_pack)
        self.vbox_advanced.addWidget(self.skip_event_pack)
        self.vbox_advanced.addWidget(self.not_skip_whitegossypium)
        self.vbox_advanced.addWidget(self.fight_to_last_man)
        self.vbox_advanced.addWidget(self.re_claim_rewards)
        for part in self._re_claim_parts:
            self.vbox_advanced.addWidget(part)
        self.vbox_advanced.addWidget(self.global_hint)
        self.vbox_advanced.addWidget(self.mirror_keyboard_navigation)
        self.vbox_advanced.addWidget(self.mirror_keyboard_simple_pathfinding)

        self.card_layout.insertWidget(self.card_layout.count() - 1, self.mirror_count)

    def _create_mirror_bar(self, current: int, total: int, hard: bool = False) -> TextProgressBar:
        """创建进度条"""
        self._bar_hard = hard
        bar = TextProgressBar(self)
        self.bar_layout = QVBoxLayout()
        self.bar_layout.addWidget(bar)

        bar_width = int(200)
        bar_height = int(bar_width / 10)
        bar.setFixedHeight(bar_height)
        bar.setFixedWidth(bar_width)
        self.bar_layout.setAlignment(Qt.AlignRight)
        self.bar_layout.setContentsMargins(0, 0, 32, 0)
        self.card_layout.insertLayout(1, self.bar_layout)

        QT_TRANSLATE_NOOP("PageCard", "镜 牢 进 度 ")
        if hard:
            text = self.tr("镜 牢 进 度 ( 困 难 ) ")
        else:
            text = self.tr("镜 牢 进 度 ( 普 通 ) ")

        if total >= 9000:
            bar.setFormat(f"{text}: %v / ∞")
        else:
            bar.setFormat(f"{text}: %v / %m")

        bar.show()
        bar.setRange(0, total)
        bar.setValue(current)

        return bar

    def update_mirror_bar(self, current: int, total: int, hard: bool = False):
        """更新进度条 若不存在则新建"""
        self._bar_hard = hard
        if self.bar is not None:
            if hard:
                text = self.tr("镜 牢 进 度 ( 困 难 ) ")
            else:
                text = self.tr("镜 牢 进 度 ( 普 通 ) ")
            if total > self.bar.maximum() and total > 0:
                self.bar.setRange(0, total)
            self.bar.setValue(current)
            if total >= 9000:
                self.bar.specialValue = current
                self.bar.setFormat(f"{text}: %raw / ∞")
                self.bar.setValue(total)
                self.bar.setUseAni(False)
            elif total <= 0:
                self.bar.hide()
                self.bar.setFormat(f"{text}: %v / %m")
            else:
                if self.bar.isHidden():
                    self.bar.show()
                self.bar.setUseAni(True)
                self.bar.setFormat(f"{text}: %v / %m")
        else:
            self.bar = self._create_mirror_bar(current, total, hard)

    def destroy_mirror_bar(self):
        """销毁进度条"""
        if self.bar is not None:
            log.info(
                f"已完成{'困难镜牢' if self._bar_hard else '普通镜牢'}进度 {self.bar.value() if self.bar.maximum() < 9000 else self.bar.specialValue} / {self.bar.maximum()}"
            )
            self.bar.deleteLater()
            self.bar = None
        if self.bar_layout is not None:
            self.bar_layout.deleteLater()
            self.bar_layout = None

    def get_setting(self):
        team_toggle_button_group.clear()
        cfg.normalize_and_sync_team_state(persist=False)
        self.page_general.setUpdatesEnabled(False)
        try:
            for i in range(1, 21):
                if self.findChild(MirrorTeamCombination, f"team_{i}") is not None:
                    self.remove_team_card(f"team_{i}")
                if cfg.config.teams.get(f"{i}", None) is not None:
                    self.vbox_general.insertWidget(
                        self.vbox_general.count() - 1,
                        MirrorTeamCombination(i, f"the_team_{i}", f"编队{i}", None, f"team{i}_setting"),
                    )
        finally:
            self.page_general.setUpdatesEnabled(True)
        QT_TRANSLATE_NOOP("MirrorTeamCombination", "编队")
        self.refresh()

    def new_team(self):
        number = len(team_toggle_button_group) + 1
        if number < 20:
            self.page_general.setUpdatesEnabled(False)
            try:
                newTeamComb = MirrorTeamCombination(
                    number,
                    f"the_team_{number}",
                    f"编队{number}",
                    None,
                    f"team{number}_setting",
                )

                newTeamComb.retranslateUi()
                self.vbox_general.insertWidget(self.vbox_general.count() - 1, newTeamComb)
            finally:
                self.page_general.setUpdatesEnabled(True)

            if cfg.config.teams.get(f"{number}", None) is None:
                cfg.config.teams[f"{number}"] = TeamSetting()
                cfg.normalize_and_sync_team_state()
                theme_list.create_team_weight_config(number)

    def show_team_creation_menu(self):
        """显示菜单，提供从头创建队伍或从文件创建的选项"""
        menu = RoundMenu(parent=self)

        create_new_action = Action(FIF.ADD, self.tr("创建空白队伍"))
        create_new_action.triggered.connect(self.new_team)
        menu.addAction(create_new_action)

        create_from_file_action = Action(FIF.FOLDER_ADD, self.tr("从现有配置创建"))
        create_from_file_action.triggered.connect(self.create_team_from_file)
        menu.addAction(create_from_file_action)

        # 在按钮位置显示菜单
        menu.exec(self.add_team_button.mapToGlobal(self.add_team_button.rect().bottomLeft()))

    def create_team_from_file(self):
        """从导入的配置文件创建新队伍"""
        # 打开文件对话框选择 YAML 文件
        file_path, _ = QFileDialog.getOpenFileName(self, self.tr("选择队伍配置文件"), "", "YAML Files (*.yaml *.yml)")

        if not file_path:
            return

        # 从文件导入队伍设置
        team_setting, theme_pack_weight, missing_fields = import_team_settings(file_path, 1)

        if team_setting is None:
            MessageBox(self.tr("导入失败"), self.tr("无法读取配置文件，请检查文件格式是否正确。"), self).exec()
            return

        # 如果字段缺失则显示警告
        if missing_fields:
            missing_text = "\n- ".join(missing_fields)
            w = MessageBox(
                self.tr("缺少字段"),
                self.tr(f"配置文件中缺少以下字段：\n- {missing_text}\n\n将使用默认值填充这些字段。是否继续？"),
                self,
            )
            w.yesButton.setText(self.tr("继续"))
            w.cancelButton.setText(self.tr("取消"))
            if not w.exec():
                return

        # 自动递增到下一个可用的队伍槽位
        existing_teams = sorted([int(k) for k in cfg.config.teams.keys()])

        # 查找下一个可用槽位
        team_num = None
        for i in range(1, 21):
            if i not in existing_teams:
                team_num = i
                break

        if team_num is None:
            MessageBox(self.tr("无可用队伍槽位"), self.tr("已达到最大队伍数量（20个），无法创建新队伍。"), self).exec()
            return

        # 应用导入的设置
        try:
            apply_team_settings(team_num, team_setting, theme_pack_weight)

            # 添加到 teams_be_select 和 teams_order
            while len(cfg.config.teams_be_select) < team_num:
                cfg.config.teams_be_select.append(False)
            while len(cfg.config.teams_order) < team_num:
                cfg.config.teams_order.append(0)

            # 刷新界面
            self.get_setting()

            InfoBar.success(
                title=self.tr("导入成功"),
                content=self.tr(f"已成功从文件创建队伍 {team_num}"),
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP,
                duration=2000,
                parent=self,
            )
        except Exception as e:
            log.error(f"Failed to create team from file: {e}")
            MessageBox(self.tr("创建失败"), self.tr(f"创建队伍时出错：{str(e)}"), self).exec()

    def remove_team_card(self, target: str):
        try:
            team = self.findChild(MirrorTeamCombination, target)
            if team is None:
                return
            self.vbox_general.removeWidget(team)
            team.setParent(None)
            team.deleteLater()
            team = None
        except Exception as e:
            log.error(f"delete_team 出错：{e}")

    def delete_team(self, target: str):
        try:
            team = self.findChild(MirrorTeamCombination, target)
            if team is not None:
                team_order_box = team.findChild(BaseCheckBox, f"the_team_{team.team_number}")
                if team_order_box is not None:
                    team_order_box.set_check_false()
            number = int(target.split("_")[-1])
            self.remove_team_card(target)

            cfg.remove_team_from_queue(number)
            cfg.config.teams.pop(f"{number}", None)
            theme_list.delete_team_weight_config(number)

            self.refresh_team_setting_card()
        except Exception as e:
            log.error(f"delete_team 出错：{e}")

    def refresh_team_setting_card(self):
        old_to_new = {}
        compact_teams = {}
        for new_index, old_index in enumerate(sorted(cfg.config.teams, key=lambda k: int(k)), start=1):
            old_number = int(old_index)
            old_to_new[old_number] = new_index
            team_setting = cfg.config.teams[old_index]
            compact_teams[f"{new_index}"] = team_setting
            if new_index != old_number:
                theme_list.set_team_weight_config_from_team(new_index, old_number)
                theme_list.delete_team_weight_config(old_number)

        cfg.config.teams = compact_teams
        cfg.reindex_team_queue(old_to_new)

        cfg.save()
        self.get_setting()

    def refresh(self):
        mirror_teams = self.findChildren(MirrorTeamCombination)
        teams_order = cfg.config.teams_order
        for team in mirror_teams:
            number = team.team_number
            idx = number - 1
            if idx < len(teams_order) and teams_order[idx] != 0:
                team.order.setText(str(teams_order[idx]))
            else:
                team.order.setText("")

    def connect_mediator(self):
        # 连接所有可能信号
        mediator.delete_team_setting.connect(self.delete_team)
        mediator.refresh_teams_order.connect(self.refresh)
        mediator.mirror_signal.connect(self.update_mirror_bar)
        mediator.mirror_bar_kill_signal.connect(self.destroy_mirror_bar)

    def retranslateUi(self):
        self.mirror_count.retranslateUi()
        self.hard_mirror.retranslateUi()
        self.no_weekly_bonuses.retranslateUi()
        self.floor_3_exit.retranslateUi()
        self.infinite_dungeons.retranslateUi()
        self.save_rewards.retranslateUi()
        self.hard_mirror_single_bonuses.retranslateUi()
        self.select_event_pack.retranslateUi()
        self.skip_event_pack.retranslateUi()
        self.re_claim_rewards.retranslateUi()
        for part in self._re_claim_parts:
            part.retranslateUi()
        self.not_skip_whitegossypium.retranslateUi()
        self.fight_to_last_man.retranslateUi()
        self.global_hint.retranslateUi()
        self.mirror_keyboard_navigation.retranslateUi()
        self.mirror_keyboard_simple_pathfinding.retranslateUi()
        self.add_team_button.setToolTip(self.tr("添加队伍"))
        for child in self.findChildren(MirrorTeamCombination):
            child.retranslateUi()

        super().retranslateUi()


def transform_image_url(self, tokens, idx, options, env):
    """将本地图片路径转换为 'dimmed:' scheme 以触发 loadResource 处理"""
    token = tokens[idx]
    src = token.attrs.get("src", "")

    if isinstance(src, str) and not src.startswith(("http://", "https://", "dimmed:")):
        url = QUrl(src)
        new_src = ("." + url.path()) if url.path().startswith("/") else src
        tokens[idx].attrSet("src", "dimmed:" + new_src)

    return self.image(tokens, idx, options, env)


class ThemeAwareTextBrowser(TextBrowser):
    """
    支持主题感知图片渲染的自定义 TextBrowser。

    重写 loadResource 处理 'dimmed:' URI scheme，
    在深色模式下对图片应用半透明黑色叠加层以降低亮度。
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._apply_theme_style()

    def _apply_theme_style(self):
        """设置 HTML body 一致的背景色"""
        self.layer.hide()  # 隐藏指示线
        light, dark = get_theme_aware_text_browser_qss()
        setCustomStyleSheet(self, light, dark)

    def _dimImage(self, image: QImage, opacity: int = 128) -> QImage:
        """对图片应用暗化效果"""
        dimmed = QImage(image.size(), QImage.Format_ARGB32_Premultiplied)
        dimmed.fill(Qt.transparent)

        painter = QPainter(dimmed)
        painter.drawImage(0, 0, image)
        painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
        painter.fillRect(dimmed.rect(), QColor(0, 0, 0, opacity))
        painter.end()
        return dimmed

    def loadResource(self, type, name):
        """加载资源，支持 dimmed: scheme 的图片暗化处理"""
        if type == QTextDocument.ImageResource and name.scheme() == "dimmed":
            # 提取实际路径
            path = name.path() or name.toString().split(":", 1)[1]

            image = QImage(path)
            if not image.isNull():
                return self._dimImage(image) if isDarkTheme() else image

        return super().loadResource(type, name)


class MarkdownViewer(QWidget):
    def __init__(self, file_path: str, parent=None):
        super().__init__(parent=parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)  # 移除布局边距
        layout.setSpacing(0)  # 移除布局间距
        self.setLayout(layout)

        LanguageManager().register_component(self)

        self.text_browser = ThemeAwareTextBrowser()
        self.text_browser.scrollDelegate.verticalSmoothScroll.setSmoothMode(SmoothMode.LINEAR)
        self.text_browser.scrollDelegate.verticalSmoothScroll.duration = 100
        self.text_browser.setOpenExternalLinks(False)
        # 链接全部由 handle_link_clicked 处理，QTextBrowser 自己不跳转
        self.text_browser.setOpenLinks(False)
        self.text_browser.anchorClicked.connect(self.handle_link_clicked)
        self.text_browser.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)  # 禁用右键菜单

        self.md = (
            MarkdownIt("commonmark", {"html": True})
            .enable("linkify")
            .enable("table")
            .enable("strikethrough")
            .use(
                anchors_plugin,
                max_level=4,
                slug_func=lambda s: s.lower().replace(" ", "-"),
            )
        )
        self.md.add_render_rule("image", transform_image_url)
        self.md.use(imgdiv_plugin, class_name="figure", focusable=False, align="center")

        self.md.add_render_rule("div_open", render_div_open)
        self.md.add_render_rule("div_close", render_div_close)

        self.html = """
        <html>
            <body>
                <h1>帮助页面加载失败！</h1>
            </body>
        </html>
        """

        layout.addWidget(self.text_browser)
        self.help_path = file_path

        # 在设置 help_path 后连接主题变化信号
        qconfig.themeChanged.connect(self.updateStyle)
        self.reset_viewer()

    def reset_viewer(self):
        if os.path.exists(self.help_path):
            self.load_markdown(self.help_path)
            self._use_css_body_font_size()
            self.text_browser.setHtml(self.html)
        else:
            self.text_browser.setPlainText(f"错误: 无法加载文件 {self.help_path}，请检查文件路径是否正确。")

    def _use_css_body_font_size(self):
        """Qt 不认 CSS 里 h1–h6 的 font-size，只按文档默认字号放大缩小。
        默认字号要和 CSS 正文一样是 16px，否则 h4 会比正文还小（14px）。"""
        document = self.text_browser.document()
        font = document.defaultFont()
        font.setPixelSize(16)
        document.setDefaultFont(font)

    def handle_link_clicked(self, url: QUrl):
        """
        处理 QTextBrowser 中点击链接的逻辑。本地帮助文档在帮助页内打开，README 和网页链接用浏览器打开。
        """
        action = resolve_help_link(
            url.toString(QUrl.ComponentFormattingOption.FullyEncoded), self.help_path, repo_url=REPO_URL
        )
        if isinstance(action, OpenExternal):
            QDesktopServices.openUrl(QUrl(action.url))
        elif isinstance(action, ShowDoc):
            self.help_path = action.path
            self.reset_viewer()
            if action.fragment:
                self.text_browser.scrollToAnchor(action.fragment)
        elif isinstance(action, ScrollTo):
            if action.fragment:
                self.text_browser.scrollToAnchor(action.fragment)
            else:
                self.text_browser.verticalScrollBar().setValue(0)

    def load_markdown(self, file_path: str):
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                markdown_text = f.read()

                html_body = self.md.render(markdown_text)
                css_content = self._get_css_content()

                # 添加 HTML 头部
                self.html = f"""
                <html>
                <head>
                    <style>
                    {css_content}
                    </style>
                </head>
                <body class="markdown-body">
                    {html_body}
                </body>
                </html>
                """
        except Exception as e:
            self.text_browser.setPlainText(f"错误: 无法加载文件\n{str(e)}")

    def _get_css_content(self) -> str:
        """获取当前主题的 CSS 内容"""
        if isDarkTheme():
            css_path = "assets/styles/github-markdown-dark.css"
        else:
            css_path = "assets/styles/github-markdown-light.css"

        if os.path.exists(css_path):
            with open(css_path, "r", encoding="utf-8") as css_file:
                return css_file.read()
        return ""

    def retranslateUi(self, lang_code):
        if lang_code == "zh_CN":
            self.help_path = "./assets/doc/zh/How_to_use.md"
        else:
            self.help_path = "./assets/doc/en/How_to_use_EN.md"
        self.reset_viewer()

    def updateStyle(self):
        """主题变化时重新加载 HTML 以应用新的 CSS"""
        self.reset_viewer()
