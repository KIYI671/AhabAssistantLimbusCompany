import datetime

from PySide6.QtCore import QT_TRANSLATE_NOOP, QCoreApplication, QPoint, Qt, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QFileDialog,
    QHBoxLayout,
    QSizePolicy,
    QWidget,
)
from qfluentwidgets import (
    ExpandLayout,
    IndicatorPosition,
    InfoBarPosition,
    ScrollArea,
    SettingCard,
    SmoothMode,
    SwitchButton,
    Theme,
    setTheme,
)
from qfluentwidgets import FluentIcon as FIF

from app import win_input_type_options
from app.base_combination import (
    BasePrimaryPushSettingCard,
    BasePushSettingCard,
    BaseSettingCardGroup,
    ComboBoxSettingCard,
    DailySettingCard,
    HotkeySettingCard,
    PushSettingCardChance,
    PushSettingCardDate,
    PushSettingCardMirrorchyan,
    PushSettingCardText,
    SwitchSettingCard,
)
from app.card.messagebox_custom import BaseInfoBar
from app.common.bindings import bind_switch
from app.common.theme import Spacing
from app.language_manager import SUPPORTED_LANG_NAME, LanguageManager
from app.theme_pack_setting_interface import ThemePackSettingDialog
from app.widget.setting_nav import SettingNav
from app.workers.update import check_update
from module.config import cfg, theme_list
from module.system.scheduler import ScheduleHelper
from utils.adb_endpoint import normalize_adb_host


class SettingInterface(QWidget):
    # 手动检查图片资源更新请求，由主窗口统一接管后续流程。
    manualResourceSyncRequested = Signal()

    def __init__(self, parent=None):
        """初始化设置页及其资源同步入口。

        参数:
            parent: Qt 父对象。
        """
        super().__init__(parent=parent)
        # 先创建基础界面骨架、卡片和导航结构。
        self.__init_widget()
        self.__init_card()
        self.__initLayout()
        self.__init_nav()

        # 最后连接交互信号并注册到语言管理器。
        self.__connect_signal()
        self.setObjectName("SettingInterface")

        LanguageManager().register_component(self)

    def __init_widget(self):
        # main container
        self.main_layout = QHBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.main_layout.setSpacing(0)

        # left navigation frame
        self.setting_nav = SettingNav(self)
        self._scrolling_from_nav = False

        # right scroll area with existing content
        self.content_scroll = ScrollArea(self)
        self.content_scroll.setObjectName("contentScroll")
        self.content_scroll.setSmoothMode(SmoothMode.LINEAR, Qt.Orientation.Vertical)
        self.content_scroll.scrollDelagate.verticalSmoothScroll.duration = 100
        self.content_scroll.setWidgetResizable(True)
        self.content_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        self.scroll_widget = QWidget()
        self.scroll_widget.setObjectName("scrollWidget")
        self.expand_layout = ExpandLayout(self.scroll_widget)
        # 右边距给悬浮滚动条留位置
        self.expand_layout.setContentsMargins(Spacing.M, 0, Spacing.L, Spacing.L)
        self.content_scroll.setWidget(self.scroll_widget)
        self.content_scroll.enableTransparentBackground()

        # assemble
        self.main_layout.addWidget(self.setting_nav)
        self.main_layout.addWidget(self.content_scroll)
        self.main_layout.setStretch(0, 0)
        self.main_layout.setStretch(1, 1)

        # give nav a fixed width and prevent stretch
        self.setting_nav.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Expanding)
        self.content_scroll.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def __init_card(self):
        """初始化设置页中全部设置卡片。"""
        # 第一组：创建游戏、模拟器、启动方式等基础设置卡片。
        self.game_setting_group = BaseSettingCardGroup(
            QT_TRANSLATE_NOOP("BaseSettingCardGroup", "游戏设置"), self.scroll_widget
        )
        self.game_setting_card = ComboBoxSettingCard(
            "select_team_by_order",
            FIF.SEARCH,
            QT_TRANSLATE_NOOP("ComboBoxSettingCard", "选择队伍方式"),
            QT_TRANSLATE_NOOP(
                "ComboBoxSettingCard",
                "使用队伍名为识别“TEAMS#XX”/“编队#XX”的队伍，使用序号为使用从上到下第X个队伍",
            ),
            texts={
                QT_TRANSLATE_NOOP("ComboBoxSettingCard", "使用队伍名"): False,
                QT_TRANSLATE_NOOP("ComboBoxSettingCard", "使用队伍序号"): True,
            },
            parent=self.game_setting_group,
        )
        self.auto_hard_mirror_card = SwitchSettingCard(
            FIF.PLAY,
            QT_TRANSLATE_NOOP("SwitchSettingCard", "自动困难模式"),
            QT_TRANSLATE_NOOP(
                "SwitchSettingCard",
                "每周自动将前三场镜牢设置为困难模式执行，请确认启用了“困牢单次加成”功能",
            ),
            "auto_hard_mirror",
            parent=self.game_setting_group,
        )
        self.last_auto_hard_mirror_card = PushSettingCardDate(
            QT_TRANSLATE_NOOP("PushSettingCardDate", "修改"),
            FIF.DATE_TIME,
            QT_TRANSLATE_NOOP("PushSettingCardDate", "上次自动切换困难镜牢的时间戳"),
            "last_auto_change",
        )
        self.hard_mirror_chance_card = PushSettingCardChance(
            QT_TRANSLATE_NOOP("PushSettingCardChance", "修改"),
            FIF.UNIT,
            QT_TRANSLATE_NOOP("PushSettingCardChance", "困难模式剩余次数"),
            config_name="hard_mirror_chance",
            max_value=3,
            content=QT_TRANSLATE_NOOP("PushSettingCardChance", "第一次运行请手动设定，之后将自动修改"),
            on_confirm=self._on_hard_mirror_chance_confirm,
        )
        self.win_input_type_card = ComboBoxSettingCard(
            "win_input_type",
            FIF.CONNECT,
            QT_TRANSLATE_NOOP("ComboBoxSettingCard", "操控方式"),
            "  ",
            texts=win_input_type_options,
            parent=self.game_setting_group,
        )
        self.memory_protection = SwitchSettingCard(
            FIF.FRIGID,
            QT_TRANSLATE_NOOP("SwitchSettingCard", "内存占用保护"),
            QT_TRANSLATE_NOOP(
                "SwitchSettingCard",
                "自动检测电脑<font color=red>总内存占用</font>，超过90%执行内存清理，防止崩溃，可能略微影响脚本速度",
            ),
            "memory_protection",
            parent=self.game_setting_group,
        )
        self.screenshot_benchmark_card = BasePrimaryPushSettingCard(
            QT_TRANSLATE_NOOP("BasePrimaryPushSettingCard", "截图测试"),
            FIF.CAMERA,
            QT_TRANSLATE_NOOP("BasePrimaryPushSettingCard", "截图性能测试"),
            QT_TRANSLATE_NOOP("BasePrimaryPushSettingCard", "测试截图功能的性能"),
            parent=self.game_setting_group,
        )

        self.simulator_setting_group = BaseSettingCardGroup(
            QT_TRANSLATE_NOOP("BaseSettingCardGroup", "模拟器设置"), self.scroll_widget
        )
        self.simulator_setting_card = SwitchSettingCard(
            FIF.MINIMIZE,
            QT_TRANSLATE_NOOP("SwitchSettingCard", "使用模拟器"),
            "",
            "simulator",
            parent=self.simulator_setting_group,
        )
        self.simulator_type_setting_card = ComboBoxSettingCard(
            "simulator_type",
            FIF.APPLICATION,
            QT_TRANSLATE_NOOP("ComboBoxSettingCard", "模拟器连接配置"),
            QT_TRANSLATE_NOOP("ComboBoxSettingCard", "选择使用的模拟器"),
            texts={
                QT_TRANSLATE_NOOP("ComboBoxSettingCard", "MuMu模拟器(推荐)"): 0,
                QT_TRANSLATE_NOOP("ComboBoxSettingCard", "BlueStacks 5"): 1,
                QT_TRANSLATE_NOOP("ComboBoxSettingCard", "其他模拟器"): 10,
            },
            parent=self.simulator_setting_group,
        )
        self.bluestacks_instance_setting_card = PushSettingCardText(
            QT_TRANSLATE_NOOP("PushSettingCardText", "修改"),
            FIF.APPLICATION,
            QT_TRANSLATE_NOOP("PushSettingCardText", "蓝叠实例名"),
            config_name="bluestacks_instance_name",
            content=QT_TRANSLATE_NOOP(
                "PushSettingCardText",
                "可留空自动选择；多开时填写内部实例名，例如 Pie64",
            ),
            parent=self.simulator_setting_group,
        )
        self.simulator_host_setting_card = PushSettingCardText(
            QT_TRANSLATE_NOOP("PushSettingCardText", "修改"),
            FIF.CONNECT,
            QT_TRANSLATE_NOOP("PushSettingCardText", "模拟器主机地址"),
            config_name="simulator_host",
            content=QT_TRANSLATE_NOOP(
                "PushSettingCardText",
                "模拟器的 ADB 主机名/IP，除非你知道你在做什么，否则保持默认即可",
            ),
            validator=normalize_adb_host,
            parent=self.simulator_setting_group,
        )
        self.simulator_port_chance_card = PushSettingCardChance(
            QT_TRANSLATE_NOOP("PushSettingCardChance", "修改"),
            FIF.TRAIN,
            QT_TRANSLATE_NOOP("PushSettingCardChance", "使用的模拟器端口号"),
            config_name="simulator_port",
            max_value=65535,
            content="",
            parent=self.simulator_setting_group,
        )
        self.start_emulator_timeout_chance_card = PushSettingCardChance(
            QT_TRANSLATE_NOOP("PushSettingCardChance", "修改"),
            FIF.TRAIN,
            QT_TRANSLATE_NOOP("PushSettingCardChance", "MuMu/蓝叠启动模拟器超时时间(秒)"),
            config_name="start_emulator_timeout",
            max_value=3600,
            content="",
            parent=self.simulator_setting_group,
        )

        self.task_stall_timeout_chance_card = PushSettingCardChance(
            QT_TRANSLATE_NOOP("PushSettingCardChance", "修改"),
            FIF.TRAIN,
            QT_TRANSLATE_NOOP("PushSettingCardChance", "任务卡死重启等待时间(秒)"),
            config_name="task_stall_timeout",
            min_value=30,
            max_value=3600,
            content=QT_TRANSLATE_NOOP(
                "PushSettingCardChance",
                "超时卡死时间设置，低性能PC/模拟器可设置更高",
            ),
            parent=self.simulator_setting_group,
        )
        self.mumu_input_recovery_card = SwitchSettingCard(
            FIF.SYNC,
            QT_TRANSLATE_NOOP("SwitchSettingCard", "MuMu 输入通道自愈与 ADB 兜底"),
            QT_TRANSLATE_NOOP(
                "SwitchSettingCard",
                "连续点击无响应时自动释放卡住触点、重连输入通道并尝试 ADB 兜底点击",
            ),
            "mumu_input_recovery_enabled",
            parent=self.simulator_setting_group,
        )

        self.game_path_group = BaseSettingCardGroup(
            QT_TRANSLATE_NOOP("BaseSettingCardGroup", "启动游戏"), self.scroll_widget
        )
        self.game_path_card = BasePushSettingCard(
            QT_TRANSLATE_NOOP("BasePushSettingCard", "修改"),
            FIF.FOLDER,
            QT_TRANSLATE_NOOP("BasePushSettingCard", "游戏路径"),
            cfg.game_path,
            parent=self.game_path_group,
        )
        self.autostart_card = SwitchSettingCard(
            FIF.POWER_BUTTON,
            QT_TRANSLATE_NOOP("SwitchSettingCard", "开机时启动 AALC"),
            "",
            "autostart",
            parent=self.game_path_group,
        )
        self.autodaily_group = BaseSettingCardGroup(
            QT_TRANSLATE_NOOP("BaseSettingCardGroup", "定时执行 AALC"),
            self.scroll_widget,
        )
        self.autodaily_wake_to_run_card = SwitchSettingCard(
            FIF.POWER_BUTTON,
            QT_TRANSLATE_NOOP("SwitchSettingCard", "定时任务唤醒计算机"),
            QT_TRANSLATE_NOOP(
                "SwitchSettingCard",
                "注册或更新定时任务时勾选“唤醒计算机运行此任务”（修改后重开对应定时开关生效）",
            ),
            "autodaily_wake_to_run",
            parent=self.autodaily_group,
        )
        self.autodaily_card = DailySettingCard(
            FIF.HISTORY,
            QT_TRANSLATE_NOOP("DailySettingCard", "定时执行 1"),
            QT_TRANSLATE_NOOP("DailySettingCard", "如果计算机处于启动状态，将在指定时间执行 AALC 任务"),
            "autodaily",
            parent=self.autodaily_group,
        )
        self.autodaily_card_2 = DailySettingCard(
            FIF.HISTORY,
            QT_TRANSLATE_NOOP("DailySettingCard", "定时执行 2"),
            None,
            "autodaily2",
            parent=self.autodaily_group,
        )
        self.autodaily_card_3 = DailySettingCard(
            FIF.HISTORY,
            QT_TRANSLATE_NOOP("DailySettingCard", "定时执行 3"),
            None,
            "autodaily3",
            parent=self.autodaily_group,
        )
        self.autodaily_card_4 = DailySettingCard(
            FIF.HISTORY,
            QT_TRANSLATE_NOOP("DailySettingCard", "定时执行 4"),
            None,
            "autodaily4",
            parent=self.autodaily_group,
        )
        self.minimize_to_tray_card = SwitchSettingCard(
            FIF.REMOVE,
            QT_TRANSLATE_NOOP("SwitchSettingCard", "最小化到托盘"),
            QT_TRANSLATE_NOOP(
                "SwitchSettingCard",
                "开启后，最小化时将隐藏到系统托盘",
            ),
            "minimize_to_tray",
            parent=self.game_path_group,
        )
        self.dingtalk_notify_card = SwitchSettingCard(
            FIF.MAIL,
            QT_TRANSLATE_NOOP("SwitchSettingCard", "钉钉通知"),
            QT_TRANSLATE_NOOP(
                "SwitchSettingCard",
                "任务完成或异常时通过本地钉钉配置推送通知",
            ),
            "dingtalk_notify_enabled",
            parent=self.game_path_group,
        )
        self.dingtalk_config_card = BasePushSettingCard(
            QT_TRANSLATE_NOOP("BasePushSettingCard", "配置"),
            FIF.SETTING,
            QT_TRANSLATE_NOOP("BasePushSettingCard", "钉钉机器人配置"),
            self._format_dingtalk_config_summary(),
            parent=self.game_path_group,
        )

        self.personal_group = BaseSettingCardGroup(
            QT_TRANSLATE_NOOP("BaseSettingCardGroup", "个性化"), self.scroll_widget
        )
        self.language_card = ComboBoxSettingCard(
            "language_in_program",
            FIF.LANGUAGE,
            QT_TRANSLATE_NOOP("ComboBoxSettingCard", "语言"),
            QT_TRANSLATE_NOOP("ComboBoxSettingCard", "设置程序 UI 使用的语言"),
            texts=SUPPORTED_LANG_NAME,
            parent=self.personal_group,
        )
        self.theme_card = ComboBoxSettingCard(
            "theme_mode",
            FIF.BRUSH,
            QT_TRANSLATE_NOOP("ComboBoxSettingCard", "应用主题"),
            QT_TRANSLATE_NOOP("ComboBoxSettingCard", "调整应用的主题外观"),
            texts={
                QT_TRANSLATE_NOOP("ComboBoxSettingCard", "跟随系统"): "AUTO",
                QT_TRANSLATE_NOOP("ComboBoxSettingCard", "亮色模式"): "LIGHT",
                QT_TRANSLATE_NOOP("ComboBoxSettingCard", "深色模式"): "DARK",
            },
            parent=self.personal_group,
        )
        self.zoom_card = ComboBoxSettingCard(
            "zoom_scale",
            FIF.ZOOM,
            QT_TRANSLATE_NOOP("ComboBoxSettingCard", "缩放"),
            QT_TRANSLATE_NOOP("ComboBoxSettingCard", "设置程序 UI 使用的缩放"),
            texts={
                QT_TRANSLATE_NOOP("ComboBoxSettingCard", "跟随系统"): 0,
                "50%": 50,
                "75%": 75,
                "90%": 90,
                "100%": 100,
                "125%": 125,
                "150%": 150,
                "175%": 175,
                "200%": 200,
            },
            parent=self.personal_group,
        )
        self.hotkey_card = HotkeySettingCard(
            QT_TRANSLATE_NOOP("BasePushSettingCard", "修改"),
            FIF.EDIT,
            QT_TRANSLATE_NOOP("BasePushSettingCard", "快捷键设置"),
            {
                QT_TRANSLATE_NOOP("BasePushSettingCard", "结束运行的脚本"): "shutdown_hotkey",
                QT_TRANSLATE_NOOP("BasePushSettingCard", "暂停脚本运行"): "pause_hotkey",
                QT_TRANSLATE_NOOP("BasePushSettingCard", "恢复脚本运行"): "resume_hotkey",
            },
            parent=self.personal_group,
        )

        self.update_group = BaseSettingCardGroup(
            QT_TRANSLATE_NOOP("BaseSettingCardGroup", "更新设置"), self.scroll_widget
        )
        self.check_update_card = SwitchSettingCard(
            FIF.SYNC,
            QT_TRANSLATE_NOOP("SwitchSettingCard", "加入预览版更新渠道"),
            "",
            "update_prerelease_enable",
            parent=self.update_group,
        )
        self.update_source_card = ComboBoxSettingCard(
            "update_source",
            FIF.CLOUD_DOWNLOAD,
            QT_TRANSLATE_NOOP("ComboBoxSettingCard", "更新源"),
            QT_TRANSLATE_NOOP("ComboBoxSettingCard", "选择更新源"),
            texts={
                QT_TRANSLATE_NOOP("ComboBoxSettingCard", "Github源"): "GitHub",
                QT_TRANSLATE_NOOP("ComboBoxSettingCard", "Mirror 酱"): "MirrorChyan",
            },
            parent=self.update_group,
        )
        self.mirrorchyan_cdk_card = PushSettingCardMirrorchyan(
            QT_TRANSLATE_NOOP("PushSettingCardMirrorchyan", "修改"),
            FIF.BOOK_SHELF,
            QT_TRANSLATE_NOOP("PushSettingCardMirrorchyan", "Mirror 酱 CDK"),
            self.parent(),
            "mirrorchyan_cdk",
            parent=self.update_group,
        )
        # 资源同步相关卡片集中放在更新设置分组下，便于用户理解它与软件更新的关系。
        self.image_resource_sync_card = SwitchSettingCard(
            FIF.SCROLL,
            QT_TRANSLATE_NOOP("SwitchSettingCard", "自动更新图片资源"),
            "",
            "image_resource_sync",
            parent=self.update_group,
        )
        self.image_resource_source_card = ComboBoxSettingCard(
            "image_resource_source",
            FIF.DOWNLOAD,
            QT_TRANSLATE_NOOP("ComboBoxSettingCard", "图片更新源"),
            texts={
                QT_TRANSLATE_NOOP("ComboBoxSettingCard", "自动"): "Auto",
                QT_TRANSLATE_NOOP("ComboBoxSettingCard", "Gitee"): "Gitee",
                QT_TRANSLATE_NOOP("ComboBoxSettingCard", "GitHub"): "GitHub",
            },
            parent=self.update_group,
        )
        self.check_image_resource_update_card = BasePrimaryPushSettingCard(
            QT_TRANSLATE_NOOP("BasePrimaryPushSettingCard", "立即检查"),
            FIF.UPDATE,
            QT_TRANSLATE_NOOP("BasePrimaryPushSettingCard", "手动检查资源更新"),
            parent=self.update_group,
        )

        # 最后一组：创建日志、关于和实验性功能等辅助设置卡片。
        self.logs_group = BaseSettingCardGroup(
            QT_TRANSLATE_NOOP("BaseSettingCardGroup", "日志设置"), self.scroll_widget
        )
        self.open_logs_card = BasePrimaryPushSettingCard(
            QT_TRANSLATE_NOOP("BasePrimaryPushSettingCard", "日志"),
            FIF.FOLDER_ADD,
            QT_TRANSLATE_NOOP("BasePrimaryPushSettingCard", "打开日志文件夹"),
            parent=self.logs_group,
        )

        self.about_group = BaseSettingCardGroup(QT_TRANSLATE_NOOP("BaseSettingCardGroup", "关于"), self.scroll_widget)
        self.github_card = BasePrimaryPushSettingCard(
            QT_TRANSLATE_NOOP("BasePrimaryPushSettingCard", "项目主页"),
            FIF.GITHUB,
            QT_TRANSLATE_NOOP("BasePrimaryPushSettingCard", "项目主页"),
            "https://github.com/KIYI671/AhabAssistantLimbusCompany",
        )
        self.discord_group_card = BasePrimaryPushSettingCard(
            QT_TRANSLATE_NOOP("BasePrimaryPushSettingCard", "加入群聊"),
            FIF.EXPRESSIVE_INPUT_ENTRY,
            QT_TRANSLATE_NOOP("BasePrimaryPushSettingCard", "discord群"),
            "https://discord.gg/vUAw98cEVe",
        )
        self.feedback_card = BasePrimaryPushSettingCard(
            QT_TRANSLATE_NOOP("BasePrimaryPushSettingCard", "提供反馈"),
            FIF.FEEDBACK,
            QT_TRANSLATE_NOOP("BasePrimaryPushSettingCard", "提供反馈"),
            QT_TRANSLATE_NOOP("BasePrimaryPushSettingCard", "帮助我们改进 AhabAssistantLimbusCompany"),
        )

        self.theme_pack_group = BaseSettingCardGroup(
            QT_TRANSLATE_NOOP("BaseSettingCardGroup", "镜牢主题包设置"),
            self.scroll_widget,
        )
        self.theme_pack_card = BasePrimaryPushSettingCard(
            QT_TRANSLATE_NOOP("BasePrimaryPushSettingCard", "配置"),
            FIF.LIBRARY,
            QT_TRANSLATE_NOOP("BasePrimaryPushSettingCard", "主题包权重配置"),
            QT_TRANSLATE_NOOP(
                "BasePrimaryPushSettingCard",
                "配置镜牢主题包的选择优先级权重",
            ),
            parent=self.theme_pack_group,
        )

        self.experimental_group = BaseSettingCardGroup(
            QT_TRANSLATE_NOOP("BaseSettingCardGroup", "实验性内容"), self.scroll_widget
        )

        self.keep_screen_awake_card = SwitchSettingCard(
            FIF.VIEW,
            QT_TRANSLATE_NOOP("SwitchSettingCard", "运行时保持屏幕唤醒"),
            QT_TRANSLATE_NOOP(
                "SwitchSettingCard",
                "任务运行中阻止系统休眠与锁屏；任务结束、停止或异常退出后会自动恢复系统默认策略",
            ),
            config_name="experimental_keep_screen_awake",
            parent=self.experimental_group,
        )
        # SettingCard 只在 __init__ 按 content 是否为空定高 70/50，之后 setContent 不会再调整高度
        self.hdr_warning_card = SettingCard(FIF.BRIGHTNESS, "", " ", parent=self.experimental_group)
        self.hdr_warning_switch = SwitchButton(self.hdr_warning_card, IndicatorPosition.RIGHT)
        self.hdr_warning_card.hBoxLayout.addWidget(self.hdr_warning_switch, 0, Qt.AlignmentFlag.AlignRight)
        self.hdr_warning_card.hBoxLayout.addSpacing(Spacing.L)
        self._retranslate_hdr_warning_card()
        bind_switch(self.hdr_warning_switch, cfg, "experimental_hdr_warning")

    def _retranslate_hdr_warning_card(self) -> None:
        # 沿用 .ts 里 SwitchSettingCard 上下文的现有词条；必须写成字面量调用，pyside6-lupdate 才能抽到
        self.hdr_warning_card.setTitle(QCoreApplication.translate("SwitchSettingCard", "HDR 检测警告"))
        self.hdr_warning_card.setContent(
            QCoreApplication.translate(
                "SwitchSettingCard",
                "任务启动时检测游戏所在显示器的 HDR 状态；开启 HDR 时提示可能发生图像识别问题",
            )
        )
        self.hdr_warning_switch.setOnText(QCoreApplication.translate("SwitchSettingCard", "开"))
        self.hdr_warning_switch.setOffText(QCoreApplication.translate("SwitchSettingCard", "关"))

    def _on_hard_mirror_chance_confirm(self, _: int) -> None:
        """手动调整困难模式次数后，同步刷新自动切换时间戳。

        参数:
            _: PushSettingCardChance 传入的确认值，此处不需要直接使用。
        """
        # 记录当前时间为新的自动切换时间戳。
        now = datetime.datetime.now()
        cfg.set_value("last_auto_change", now.timestamp())
        cfg.flush()
        # 同步刷新卡片上的缓存值和显示文本。
        self.last_auto_hard_mirror_card.config_value = now
        self.last_auto_hard_mirror_card.contentLabel.setText(now.strftime("%Y-%m-%d %H:%M"))

    def __initLayout(self):
        """将已创建的设置卡片挂载到各自分组与滚动布局中。"""
        # 先把卡片加入各自的设置分组。
        self.game_setting_group.addSettingCard(self.game_setting_card)
        self.game_setting_group.addSettingCard(self.auto_hard_mirror_card)
        self.game_setting_group.addSettingCard(self.last_auto_hard_mirror_card)
        self.game_setting_group.addSettingCard(self.hard_mirror_chance_card)
        self.game_setting_group.addSettingCard(self.win_input_type_card)
        self.game_setting_group.addSettingCard(self.memory_protection)
        self.game_setting_group.addSettingCard(self.screenshot_benchmark_card)

        self.theme_pack_group.addSettingCard(self.theme_pack_card)

        self.simulator_setting_group.addSettingCard(self.simulator_setting_card)
        self.simulator_setting_group.addSettingCard(self.simulator_type_setting_card)
        self.simulator_setting_group.addSettingCard(self.bluestacks_instance_setting_card)
        self.simulator_setting_group.addSettingCard(self.simulator_host_setting_card)
        self.simulator_setting_group.addSettingCard(self.simulator_port_chance_card)
        self.simulator_setting_group.addSettingCard(self.start_emulator_timeout_chance_card)
        self.simulator_setting_group.addSettingCard(self.task_stall_timeout_chance_card)
        self.simulator_setting_group.addSettingCard(self.mumu_input_recovery_card)

        self.game_path_group.addSettingCard(self.game_path_card)
        self.game_path_group.addSettingCard(self.autostart_card)
        self.game_path_group.addSettingCard(self.minimize_to_tray_card)
        self.game_path_group.addSettingCard(self.dingtalk_notify_card)
        self.game_path_group.addSettingCard(self.dingtalk_config_card)

        self.autodaily_group.addSettingCard(self.autodaily_wake_to_run_card)
        self.autodaily_group.addSettingCard(self.autodaily_card)
        self.autodaily_group.addSettingCard(self.autodaily_card_2)
        self.autodaily_group.addSettingCard(self.autodaily_card_3)
        self.autodaily_group.addSettingCard(self.autodaily_card_4)

        self.personal_group.addSettingCard(self.language_card)
        self.personal_group.addSettingCard(self.theme_card)
        self.personal_group.addSettingCard(self.zoom_card)
        self.personal_group.addSettingCard(self.hotkey_card)

        self.update_group.addSettingCard(self.check_update_card)
        self.update_group.addSettingCard(self.update_source_card)
        self.update_group.addSettingCard(self.mirrorchyan_cdk_card)
        self.update_group.addSettingCard(self.image_resource_sync_card)
        self.update_group.addSettingCard(self.image_resource_source_card)
        self.update_group.addSettingCard(self.check_image_resource_update_card)

        self.logs_group.addSettingCard(self.open_logs_card)

        self.about_group.addSettingCard(self.github_card)
        self.about_group.addSettingCard(self.discord_group_card)
        self.about_group.addSettingCard(self.feedback_card)

        self.experimental_group.addSettingCard(self.hdr_warning_card)
        self.experimental_group.addSettingCard(self.keep_screen_awake_card)

        # 再把各个分组按页面顺序加入主滚动布局。
        self.expand_layout.addWidget(self.game_setting_group)
        self.expand_layout.addWidget(self.theme_pack_group)
        self.expand_layout.addWidget(self.simulator_setting_group)
        self.expand_layout.addWidget(self.game_path_group)
        self.expand_layout.addWidget(self.autodaily_group)
        self.expand_layout.addWidget(self.personal_group)
        self.expand_layout.addWidget(self.update_group)
        self.expand_layout.addWidget(self.logs_group)
        self.expand_layout.addWidget(self.about_group)
        self.expand_layout.addWidget(self.experimental_group)

    def __init_nav(self):
        """初始化左侧导航栏组件"""
        # ordered navigation items: (key, title, widget)
        nav_items = [
            ("game", QT_TRANSLATE_NOOP("Nav", "游戏设置"), self.game_setting_group),
            (
                "theme_pack",
                QT_TRANSLATE_NOOP("Nav", "镜牢主题包"),
                self.theme_pack_group,
            ),
            (
                "simulator",
                QT_TRANSLATE_NOOP("Nav", "模拟器设置"),
                self.simulator_setting_group,
            ),
            ("game_path", QT_TRANSLATE_NOOP("Nav", "启动游戏"), self.game_path_group),
            ("autodaily", QT_TRANSLATE_NOOP("Nav", "定时执行"), self.autodaily_group),
            ("personal", QT_TRANSLATE_NOOP("Nav", "个性化"), self.personal_group),
            ("update", QT_TRANSLATE_NOOP("Nav", "更新设置"), self.update_group),
            ("logs", QT_TRANSLATE_NOOP("Nav", "日志设置"), self.logs_group),
            ("about", QT_TRANSLATE_NOOP("Nav", "关于"), self.about_group),
            (
                "experimental",
                QT_TRANSLATE_NOOP("Nav", "实验性"),
                self.experimental_group,
            ),
        ]

        self.setting_nav.add_nav_items(nav_items)

        # connect scroll sync
        self.setting_nav.navClicked.connect(self.__on_nav_clicked)
        self.content_scroll.verticalScrollBar().valueChanged.connect(self.__on_content_scrolled)

    def __on_nav_clicked(self, key: str, widget):
        """导航栏点击，滚动到指定内容"""
        target_y = widget.mapTo(self.scroll_widget, QPoint(0, 0)).y()
        # 滚到底也到不了最后几组时，按滚动位置算出来的会是前面的组，所以点击引起的滚动不反过来改高亮
        self._scrolling_from_nav = True
        try:
            self.content_scroll.verticalScrollBar().setValue(max(0, target_y - Spacing.S))
        finally:
            self._scrolling_from_nav = False

    def __on_content_scrolled(self, value: int):
        """内容区域滚动，同步高亮导航栏"""
        if not self._scrolling_from_nav:
            self.setting_nav.process_content_scrolled(value, self.scroll_widget)

    def __connect_signal(self):
        """连接设置页卡片与处理函数之间的信号。"""
        # 先连接按钮点击类交互，包括图片资源手动检查入口。
        self.game_path_card.clicked.connect(self.__onGamePathCardClicked)
        self.dingtalk_config_card.clicked.connect(self.__onDingTalkConfigCardClicked)
        self.open_logs_card.clicked.connect(self.__onOpenLogsCardClicked)
        self.screenshot_benchmark_card.clicked.connect(self.__onScreenshotBenchmarkCardClicked)
        self.theme_pack_card.clicked.connect(self.__onThemePackCardClicked)
        self.check_image_resource_update_card.clicked.connect(self.__onCheckImageResourceUpdateClicked)

        # 再连接配置变更类交互，保证界面动作能同步刷新配置和主题。
        self.zoom_card.valueChanged.connect(self.__onZoomCardValueChanged)
        self.win_input_type_card.valueChanged.connect(self.__onWinInputTypeChanged)
        self.__onWinInputTypeChanged()
        self.autostart_card.switchButton.checkedChanged.connect(self.__onAutostartCardChanged)
        self.check_update_card.switchButton.checkedChanged.connect(self.__onUpdatePrereleaseChanged)
        self.theme_card.valueChanged.connect(self.__onThemeCardChanged)
        self.simulator_type_setting_card.valueChanged.connect(self.__onSimulatorTypeChanged)
        self.__onSimulatorTypeChanged()

        # 最后连接外链卡片，统一复用打开 URL 的回调工厂。
        self.github_card.clicked.connect(self.__openUrl("https://github.com/KIYI671/AhabAssistantLimbusCompany"))
        self.discord_group_card.clicked.connect(self.__openUrl("https://discord.gg/vUAw98cEVe"))
        self.feedback_card.clicked.connect(
            self.__openUrl("https://github.com/KIYI671/AhabAssistantLimbusCompany/issues")
        )

    def __onGamePathCardClicked(self):
        game_path, _ = QFileDialog.getOpenFileName(self, "选择游戏路径", "", "Game Executable (LimbusCompany.exe)")
        if not game_path or cfg.game_path == game_path or not game_path.endswith("LimbusCompany.exe"):
            return
        cfg.set_value("game_path", game_path)
        self.game_path_card.setContent(game_path)

    @staticmethod
    def _format_dingtalk_config_summary() -> str:
        from module.notify import load_dingtalk_settings

        settings = load_dingtalk_settings()
        if not settings.webhook:
            return "未配置（点击右侧按钮配置触发条件与机器人信息）"
        enabled_tags = []
        if settings.notify_on_complete:
            enabled_tags.append("完成")
        if settings.notify_on_error:
            enabled_tags.append("出错")
        if settings.notify_on_stall:
            enabled_tags.append("停滞")
        if settings.notify_before_scheduled:
            enabled_tags.append("定时前")
        if settings.notify_on_log_count:
            enabled_tags.append(f"每{settings.log_count_threshold}条日志")
        if settings.notify_on_keyword and settings.keyword:
            enabled_tags.append("关键词")
        tags_text = "、".join(enabled_tags) if enabled_tags else "未勾选触发条件"
        return f"已配置 | 触发：{tags_text}"

    def __onDingTalkConfigCardClicked(self) -> None:
        from app.card.messagebox_custom import MessageBoxDingTalkConfig
        from module.notify import load_dingtalk_settings, save_dingtalk_settings

        settings = load_dingtalk_settings()
        dialog = MessageBoxDingTalkConfig(settings=settings, parent=self.window())
        if dialog.exec():
            save_dingtalk_settings(dialog.get_settings())
            self.dingtalk_config_card.setContent(self._format_dingtalk_config_summary())
            BaseInfoBar.success(
                title=QT_TRANSLATE_NOOP("BaseInfoBar", "钉钉配置已保存"),
                content=QT_TRANSLATE_NOOP("BaseInfoBar", "触发条件与机器人配置已保存并立即生效"),
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.BOTTOM_RIGHT,
                duration=4000,
                parent=self,
            )

    def __onCheckImageResourceUpdateClicked(self) -> None:
        """将手动检查图片资源的请求上抛给主窗口处理。"""
        self.manualResourceSyncRequested.emit()

    def __onUpdatePrereleaseChanged(self, isChecked: bool) -> None:
        """切换到预览版渠道后检查更新，已有检查运行时跳过。"""
        if not isChecked:
            return

        window = self.window()
        update_thread = getattr(window, "update_thread", None)
        if update_thread is not None and update_thread.isRunning():
            return

        check_update(window)

    def __onOpenLogsCardClicked(self):
        import os

        os.startfile(os.path.abspath("./logs"))

    def __onScreenshotBenchmarkCardClicked(self):
        from module.automation.screenshot import ScreenShot

        flag, time = ScreenShot.screenshot_benchmark()
        if flag:
            msg = QT_TRANSLATE_NOOP("BaseInfoBar", "10次截图平均耗时 {time:.2f} ms")
            BaseInfoBar.success(
                title=QT_TRANSLATE_NOOP("BaseInfoBar", "截图测试结束"),
                content=msg,
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.BOTTOM_RIGHT,
                duration=5000,
                parent=self,
                content_kwargs={"time": time},
            )
        else:
            msg = QT_TRANSLATE_NOOP("BaseInfoBar", "请确保LimbusCompany正在运行")
            BaseInfoBar.error(
                title=QT_TRANSLATE_NOOP("BaseInfoBar", "截图测试结束"),
                content=msg,
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.BOTTOM_RIGHT,
                duration=5000,
                parent=self,
            )

    def __onWinInputTypeChanged(self):
        input_type = cfg.get_value("win_input_type")
        if input_type == "background":
            content = QT_TRANSLATE_NOOP(
                "ComboBoxSettingCard",
                "后台模式，游戏可以在后台运行，但是<font color=red>游戏不能处于最小化状态!!</font>",
            )
            cfg.set_value("background_click", True)
        elif input_type == "foreground":
            content = QT_TRANSLATE_NOOP("ComboBoxSettingCard", "前台模式，游戏必须在显示在最上方")
            cfg.set_value("background_click", False)
        elif input_type == "window_move":
            content = QT_TRANSLATE_NOOP(
                "ComboBoxSettingCard",
                "基于移动窗口的后台模式，有效规避了后台模式需要移动鼠标的情况，<br/>但是性能和稳定性较差，<font color=red>不推荐长时间无人使用</font>",
            )
            cfg.set_value("background_click", True)
        else:
            content = QT_TRANSLATE_NOOP("ComboBoxSettingCard", "未知的输入模式，发生了错误")

        self.win_input_type_card.content = content
        self.win_input_type_card.setContent(content)
        self.win_input_type_card.retranslateUi()

    def __onSimulatorTypeChanged(self):
        self.bluestacks_instance_setting_card.setVisible(cfg.get_value("simulator_type") == 1)
        self.simulator_setting_group.adjustSize()

    def __onZoomCardValueChanged(self):
        BaseInfoBar.success(
            title=QT_TRANSLATE_NOOP("BaseInfoBar", "更改将在重新启动后生效"),
            content="",
            orient=Qt.Horizontal,
            isClosable=True,
            position=InfoBarPosition.BOTTOM_RIGHT,
            duration=5000,
            parent=self,
        )

    def __onAutostartCardChanged(self, checked: bool):
        TASK_NAME = "AALC Autostart"
        helper = ScheduleHelper()
        if checked:
            helper.register_onstart_task(TASK_NAME, "")
        else:
            helper.unregister_task(TASK_NAME)

    def __openUrl(self, url):
        return lambda: QDesktopServices.openUrl(QUrl(url))

    def __onThemePackCardClicked(self):
        """打开主题包权重配置对话框"""
        dialog = ThemePackSettingDialog(
            self,
            config_data=theme_list.config,
            save_path=theme_list.theme_pack_list_path,
        )
        dialog.exec()

    def retranslateUi(self):
        self.game_setting_group.retranslateUi()
        self.game_setting_card.retranslateUi()
        self.auto_hard_mirror_card.retranslateUi()
        self.last_auto_hard_mirror_card.retranslateUi()
        self.hard_mirror_chance_card.retranslateUi()
        self.win_input_type_card.retranslateUi()
        self.minimize_to_tray_card.retranslateUi()
        self.memory_protection.retranslateUi()
        self.screenshot_benchmark_card.retranslateUi()
        self.theme_pack_group.retranslateUi()
        self.theme_pack_card.retranslateUi()
        self.simulator_setting_group.retranslateUi()
        self.simulator_setting_card.retranslateUi()
        self.simulator_type_setting_card.retranslateUi()
        self.bluestacks_instance_setting_card.retranslateUi()
        self.simulator_host_setting_card.retranslateUi()
        self.simulator_port_chance_card.retranslateUi()
        self.start_emulator_timeout_chance_card.retranslateUi()
        self.task_stall_timeout_chance_card.retranslateUi()
        self.mumu_input_recovery_card.retranslateUi()
        self.game_path_card.retranslateUi()
        self.dingtalk_notify_card.retranslateUi()
        self.dingtalk_config_card.retranslateUi()
        self.dingtalk_config_card.setContent(self._format_dingtalk_config_summary())
        self.game_path_group.retranslateUi()
        self.autodaily_group.retranslateUi()
        self.autodaily_wake_to_run_card.retranslateUi()
        self.personal_group.retranslateUi()
        self.language_card.retranslateUi()
        self.theme_card.retranslateUi()
        self.zoom_card.retranslateUi()
        self.hotkey_card.retranslateUi()
        self.autostart_card.retranslateUi()
        self.autodaily_card.retranslateUi()
        self.autodaily_card_2.retranslateUi()
        self.autodaily_card_3.retranslateUi()
        self.autodaily_card_4.retranslateUi()
        self.update_group.retranslateUi()
        self.update_source_card.retranslateUi()
        self.check_update_card.retranslateUi()
        self.mirrorchyan_cdk_card.retranslateUi()
        self.image_resource_sync_card.retranslateUi()
        self.image_resource_source_card.retranslateUi()
        self.check_image_resource_update_card.retranslateUi()
        self.logs_group.retranslateUi()
        self.about_group.retranslateUi()
        self.open_logs_card.retranslateUi()
        self.github_card.retranslateUi()
        self.discord_group_card.retranslateUi()
        self.feedback_card.retranslateUi()
        self.experimental_group.retranslateUi()
        self._retranslate_hdr_warning_card()
        self.keep_screen_awake_card.retranslateUi()

    def __onThemeCardChanged(self):
        theme_mode = cfg.get_value("theme_mode")
        if theme_mode == "AUTO":
            setTheme(Theme.AUTO)
        elif theme_mode == "LIGHT":
            setTheme(Theme.LIGHT)
        elif theme_mode == "DARK":
            setTheme(Theme.DARK)
