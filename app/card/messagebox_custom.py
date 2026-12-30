import datetime

from PySide6.QtCore import QCoreApplication, QDate, Qt, QThread, QTime, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QIcon
from PySide6.QtWidgets import QGridLayout, QHBoxLayout, QSizePolicy
from qfluentwidgets import (
    BodyLabel,
    CalendarPicker,
    CaptionLabel,
    CheckBox,
    FluentStyleSheet,
    InfoBar,
    LineEdit,
    MessageBox,
    PasswordLineEdit,
    PrimaryPushButton,
    PushButton,
    ScrollArea,
    SpinBox,
    TimePicker,
)
from qfluentwidgets.common.icon import FluentIconBase
from qfluentwidgets.components.widgets.info_bar import InfoBarIcon, InfoBarPosition

from app.base_tools import keep_arrows_out_of_tab_order
from app.common.theme import Spacing
from module.config import cfg


class MessageBoxHtml(MessageBox):
    def __init__(self, title: str, content: str, parent=None):
        super().__init__(title, content, parent)

        self.buttonLayout.removeWidget(self.yesButton)
        self.buttonLayout.removeWidget(self.cancelButton)
        self.textLayout.removeWidget(self.contentLabel)
        self.contentLabel.clear()

        self.contentLabel = BodyLabel(content, parent)
        self.contentLabel.setObjectName("contentLabel")
        self.contentLabel.setOpenExternalLinks(True)
        self.contentLabel.linkActivated.connect(self.open_url)
        self.contentLabel.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        FluentStyleSheet.DIALOG.apply(self.contentLabel)
        self.contentLabel.setWordWrap(True)  # 启用自动换行

        # 创建滚动区域并配置
        self.scrollArea = ScrollArea(self.widget)
        self.scrollArea.setWidgetResizable(True)  # 允许内容扩展
        self.scrollArea.enableTransparentBackground()
        self.scrollArea.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)  # 隐藏水平滚动条
        self.scrollArea.setWidget(self.contentLabel)  # 将内容标签放入滚动区域
        # 设置 ScrollArea 的最小高度
        self.scrollArea.setMinimumHeight(300)

        # 添加新的跳转按钮

        self.jumpButton = PrimaryPushButton("跳转", self.buttonGroup)
        self.jumpButton.adjustSize()
        self.jumpButton.setAttribute(Qt.WA_LayoutUsesWidgetRect)
        self.jumpButton.setFocus()
        # self.jumpButton = QPushButton('跳转', parent)
        self.jumpButton.clicked.connect(
            lambda: self.open_url("https://github.com/KIYI671/AhabAssistantLimbusCompany/releases")
        )

        # 调整按钮组的大小策略（关键！）
        button_policy = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
        self.buttonGroup.setSizePolicy(button_policy)
        self.buttonGroup.setMinimumWidth(750)  # 保留最小宽度，但移除固定高度
        # self.buttonGroup.setMinimumHeight(500)  # 移除这行！避免固定高度挤压上方空间

        # 重新添加控件到布局（调整顺序和拉伸因子）
        # textLayout中滚动区域占满空间（拉伸因子1）
        self.textLayout.addWidget(self.scrollArea, 0, Qt.AlignTop)
        self.textLayout.setContentsMargins(Spacing.XL, Spacing.XL, Spacing.XL, Spacing.XL)  # 保持边距合理
        self.textLayout.setSpacing(Spacing.M)  # 保持内边距合理

        # buttonLayout中按钮均匀分布（拉伸因子1）
        self.buttonLayout.addWidget(self.cancelButton, 1, Qt.AlignVCenter)
        self.buttonLayout.addWidget(self.jumpButton, 1, Qt.AlignVCenter)
        self.buttonLayout.addWidget(self.yesButton, 1, Qt.AlignVCenter)
        self.buttonLayout.setSpacing(Spacing.M)
        self.buttonLayout.setContentsMargins(Spacing.XL, Spacing.XL, Spacing.XL, Spacing.XL)

        # 调整主布局的空间分配（textLayout占剩余空间）
        main_layout = self.layout()  # 获取主垂直布局（vBoxLayout）
        main_layout.setContentsMargins(0, 0, 0, 0)  # 移除主布局边距（可选）
        main_layout.setSpacing(0)  # 移除主布局内边距（可选）

    def open_url(self, url):
        QDesktopServices.openUrl(QUrl(url))


class MessageBoxUpdate(MessageBoxHtml):
    def __init__(self, title: str, content: str, parent=None):
        super().__init__(title, content, parent)

        self.yesButton.setText(self.tr("下载"))
        self.cancelButton.setText(self.tr("好的"))
        self.jumpButton.setText(self.tr("跳转"))


class MessageBoxConfirm(MessageBox):
    def __init__(self, title: str, content: str, parent=None):
        super().__init__(title, content, parent)

        self.buttonLayout.removeWidget(self.yesButton)
        self.buttonLayout.removeWidget(self.cancelButton)
        self.textLayout.removeWidget(self.contentLabel)
        self.contentLabel.clear()

        self.contentLabel = BodyLabel(content, parent)
        self.contentLabel.setObjectName("contentLabel")
        self.contentLabel.setOpenExternalLinks(True)
        self.contentLabel.linkActivated.connect(self.open_url)
        self.contentLabel.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        FluentStyleSheet.DIALOG.apply(self.contentLabel)

        self.buttonLayout.addWidget(self.cancelButton, 1, Qt.AlignVCenter)
        self.buttonLayout.addWidget(self.yesButton, 1, Qt.AlignVCenter)
        self.textLayout.addWidget(self.contentLabel, 0, Qt.AlignTop)
        self.yesButton.setText(self.tr("确认"))
        self.cancelButton.setText(self.tr("取消"))

    def open_url(self, url):
        QDesktopServices.openUrl(QUrl(url))


class MessageBoxEdit(MessageBox):
    def __init__(self, title: str, content: str, parent=None):
        super().__init__(title, content, parent)

        self.text = title

        self.textLayout.removeWidget(self.contentLabel)
        self.contentLabel.clear()

        self.yesButton.setText(self.tr("确认"))
        self.cancelButton.setText(self.tr("取消"))

        self.lineEdit = LineEdit(self)
        self.lineEdit.setText(self.content)
        self.lineEdit.returnPressed.connect(self.yesButton.click)

        self.textLayout.addWidget(self.lineEdit, 0, Qt.AlignTop)

        self.buttonGroup.setMinimumWidth(400)

        self.lineEdit.setFocus()

    def getText(self):
        return self.lineEdit.text()

    def retranslateUi(self):
        text = self.tr(self.text)
        self.titleLabel.setText(text)


class MessageBoxWarning(MessageBox):
    def __init__(self, title: str, content: str, parent=None):
        super().__init__(title, content, parent)

        self.yesButton.setText(self.tr("我已了解以上信息"))
        if cfg.language_in_program == "en":
            self.buttonGroup.setMinimumWidth(350)
        self.cancelButton.setHidden(True)


class BaseInfoBar(InfoBar):
    def __init__(
        self,
        icon: InfoBarIcon | FluentIconBase | QIcon | str,
        title: str,
        content: str,
        orient=Qt.Horizontal,
        isClosable=True,
        duration=1000,
        position=InfoBarPosition.TOP_RIGHT,
        parent=None,
        title_kwargs=None,
        content_kwargs=None,
    ):
        if title_kwargs is not None:
            title = title.format(**title_kwargs)
        if content_kwargs is not None:
            content = content.format(**content_kwargs)
        super().__init__(icon, title, content, orient, isClosable, duration, position, parent)

    @classmethod
    def new(
        cls,
        icon,
        title,
        content,
        orient=Qt.Horizontal,
        isClosable=True,
        duration=1000,
        position=InfoBarPosition.TOP_RIGHT,
        parent=None,
        title_kwargs=None,
        content_kwargs=None,
    ):
        w = BaseInfoBar(
            icon,
            QCoreApplication.translate("BaseInfoBar", title),
            QCoreApplication.translate("BaseInfoBar", content),
            orient,
            isClosable,
            duration,
            position,
            parent,
            title_kwargs=title_kwargs,
            content_kwargs=content_kwargs,
        )
        w.show()
        return w

    @classmethod
    def info(
        cls,
        title,
        content,
        orient=Qt.Horizontal,
        isClosable=True,
        duration=1000,
        position=InfoBarPosition.TOP_RIGHT,
        parent=None,
        title_kwargs=None,
        content_kwargs=None,
    ):
        return cls.new(
            InfoBarIcon.INFORMATION,
            title,
            content,
            orient,
            isClosable,
            duration,
            position,
            parent,
            title_kwargs=title_kwargs,
            content_kwargs=content_kwargs,
        )

    @classmethod
    def success(
        cls,
        title,
        content,
        orient=Qt.Horizontal,
        isClosable=True,
        duration=1000,
        position=InfoBarPosition.TOP_RIGHT,
        parent=None,
        title_kwargs=None,
        content_kwargs=None,
    ):
        return cls.new(
            InfoBarIcon.SUCCESS,
            title,
            content,
            orient,
            isClosable,
            duration,
            position,
            parent,
            title_kwargs=title_kwargs,
            content_kwargs=content_kwargs,
        )

    @classmethod
    def warning(
        cls,
        title,
        content,
        orient=Qt.Horizontal,
        isClosable=True,
        duration=1000,
        position=InfoBarPosition.TOP_RIGHT,
        parent=None,
        title_kwargs=None,
        content_kwargs=None,
    ):
        return cls.new(
            InfoBarIcon.WARNING,
            title,
            content,
            orient,
            isClosable,
            duration,
            position,
            parent,
            title_kwargs=title_kwargs,
            content_kwargs=content_kwargs,
        )

    @classmethod
    def error(
        cls,
        title,
        content,
        orient=Qt.Horizontal,
        isClosable=True,
        duration=1000,
        position=InfoBarPosition.TOP_RIGHT,
        parent=None,
        title_kwargs=None,
        content_kwargs=None,
    ):
        return cls.new(
            InfoBarIcon.ERROR,
            title,
            content,
            orient,
            isClosable,
            duration,
            position,
            parent,
            title_kwargs=title_kwargs,
            content_kwargs=content_kwargs,
        )


_EARLIEST_DATE = datetime.datetime(2024, 5, 18)


class MessageBoxDate(MessageBox):
    def __init__(self, title: str, content: datetime.datetime, parent=None):
        super().__init__(title, "", parent)

        self.textLayout.removeWidget(self.contentLabel)
        self.contentLabel.clear()

        self.yesButton.setText(self.tr("确认"))
        self.cancelButton.setText(self.tr("取消"))

        self.datePicker = CalendarPicker(self)
        self.datePicker.setDate(QDate(content.year, content.month, content.day))
        self.timePicker = TimePicker(self)
        self.timePicker.setTime(QTime(content.hour, content.minute))

        pickers = QHBoxLayout()
        pickers.setSpacing(Spacing.S)
        pickers.addWidget(self.datePicker, 1)
        pickers.addWidget(self.timePicker)
        self.textLayout.addLayout(pickers)

        self.earliest_hint = CaptionLabel(
            self.tr("早于 {0} 的日期会按 {0} 保存").format(_EARLIEST_DATE.date().isoformat()), self
        )
        self.earliest_hint.setWordWrap(True)
        self.textLayout.addWidget(self.earliest_hint)
        self._show_hint_for_early_date()
        self.datePicker.dateChanged.connect(self._show_hint_for_early_date)

        self.buttonGroup.setMinimumWidth(480)

    def _show_hint_for_early_date(self) -> None:
        self.earliest_hint.setVisible(self.datePicker.getDate().toPython() < _EARLIEST_DATE.date())

    def getDateTime(self):
        picked = datetime.datetime.combine(self.datePicker.getDate().toPython(), self.timePicker.getTime().toPython())
        # 时间戳为 0 时程序会崩溃，最早只能选到仓库创建那天
        return max(picked, _EARLIEST_DATE)


class MessageBoxSpinbox(MessageBox):
    def __init__(self, title: str, config_name: str, parent=None, max_value=3, min_value=0):
        super().__init__(title, "", parent)

        self.text = title

        self.textLayout.removeWidget(self.contentLabel)
        self.contentLabel.clear()

        self.yesButton.setText(self.tr("确认"))
        self.cancelButton.setText(self.tr("取消"))

        self.box = SpinBox(self)
        keep_arrows_out_of_tab_order(self.box)
        initial_value = cfg.get_value(config_name, 0)
        max_int = int(max_value)
        self.box.setMinimum(int(min_value))
        self.box.setMaximum(max_int)
        self.box.setValue(int(initial_value))

        self.textLayout.addWidget(self.box, 0, Qt.AlignTop)

        self.buttonGroup.setMinimumWidth(250)

    def getValue(self):
        return self.box.value()

    def retranslateUi(self):
        text = self.tr(self.text)
        self.titleLabel.setText(text)


class _DingTalkTestWorker(QThread):
    finished_result = Signal(bool, str)

    def __init__(self, webhook: str, secret: str, parent=None):
        super().__init__(parent)
        self._webhook = webhook
        self._secret = secret

    def run(self):
        from module.notify import send_dingtalk_test_message

        ok, msg = send_dingtalk_test_message(self._webhook, self._secret)
        self.finished_result.emit(ok, msg)


class MessageBoxDingTalkConfig(MessageBox):
    """钉钉自定义机器人配置对话框（对齐 MAA 外部通知条件逻辑）。"""

    def __init__(self, settings=None, parent=None):
        super().__init__(self.tr("钉钉机器人通知配置"), "", parent)
        from module.notify import DingTalkSettings

        cfg_obj = settings if settings is not None else DingTalkSettings()

        self.textLayout.removeWidget(self.contentLabel)
        self.contentLabel.clear()

        # 1. 触发条件分组（对齐 MAA 外部通知）
        cond_title = BodyLabel(self.tr("在以下条件下发送外部通知"), self)
        cond_grid = QGridLayout()
        cond_grid.setSpacing(Spacing.S)

        self.cb_complete = CheckBox(self.tr("当任务完成后"), self)
        self.cb_complete.setChecked(cfg_obj.notify_on_complete)
        self.cb_error = CheckBox(self.tr("当任务出错时"), self)
        self.cb_error.setChecked(cfg_obj.notify_on_error)
        self.cb_stall = CheckBox(self.tr("当任务日志输出停滞时"), self)
        self.cb_stall.setChecked(cfg_obj.notify_on_stall)
        self.cb_scheduled = CheckBox(self.tr("定时执行前"), self)
        self.cb_scheduled.setChecked(cfg_obj.notify_before_scheduled)

        cond_grid.addWidget(self.cb_complete, 0, 0)
        cond_grid.addWidget(self.cb_error, 0, 1)
        cond_grid.addWidget(self.cb_stall, 1, 0)
        cond_grid.addWidget(self.cb_scheduled, 1, 1)

        log_count_row = QHBoxLayout()
        log_count_row.setSpacing(Spacing.S)
        self.cb_log_count = CheckBox(self.tr("出现新日志条数"), self)
        self.cb_log_count.setChecked(cfg_obj.notify_on_log_count)
        self.spin_log_count = SpinBox(self)
        keep_arrows_out_of_tab_order(self.spin_log_count)
        self.spin_log_count.setRange(5, 1000)
        self.spin_log_count.setValue(max(5, int(cfg_obj.log_count_threshold)))
        self.spin_log_count.setEnabled(cfg_obj.notify_on_log_count)
        self.cb_log_count.toggled.connect(self.spin_log_count.setEnabled)
        log_count_row.addWidget(self.cb_log_count)
        log_count_row.addWidget(self.spin_log_count)
        log_count_row.addStretch(1)

        keyword_row = QHBoxLayout()
        keyword_row.setSpacing(Spacing.S)
        self.cb_keyword = CheckBox(self.tr("日志中出现特定内容时"), self)
        self.cb_keyword.setChecked(cfg_obj.notify_on_keyword)
        self.keyword_input = LineEdit(self)
        self.keyword_input.setPlaceholderText(self.tr("关键词（多个用逗号分隔）"))
        self.keyword_input.setText(cfg_obj.keyword)
        self.keyword_input.setEnabled(cfg_obj.notify_on_keyword)
        self.cb_keyword.toggled.connect(self.keyword_input.setEnabled)
        keyword_row.addWidget(self.cb_keyword)
        keyword_row.addWidget(self.keyword_input, 1)

        # 2. 附带先前日志
        self.cb_recent_logs = CheckBox(self.tr("附带先前日志（发送通知时附加最近 10 条关键日志）"), self)
        self.cb_recent_logs.setChecked(cfg_obj.include_recent_logs)

        # 3. 通知渠道（DingTalk）
        channel_title = BodyLabel(self.tr("DingTalk 渠道配置"), self)
        guide = CaptionLabel(
            self.tr("在钉钉群「群设置 → 智能群助手 → 自定义机器人」开启加签，填入 Webhook（或 access_token）与加签密钥。"),
            self,
        )
        guide.setWordWrap(True)

        webhook_label = CaptionLabel(self.tr("Access Token / Webhook 地址"), self)
        self.webhook_input = PasswordLineEdit(self)
        self.webhook_input.setPlaceholderText("https://oapi.dingtalk.com/robot/send?access_token=... 或仅填 access_token")
        self.webhook_input.setText(cfg_obj.webhook)

        secret_label = CaptionLabel(self.tr("加签密钥（可选）"), self)
        self.secret_input = PasswordLineEdit(self)
        self.secret_input.setPlaceholderText("SEC...（未开启加签可留空）")
        self.secret_input.setText(cfg_obj.secret)

        self.status_label = CaptionLabel("", self)
        self.status_label.setWordWrap(True)

        self.textLayout.addWidget(cond_title)
        self.textLayout.addLayout(cond_grid)
        self.textLayout.addLayout(log_count_row)
        self.textLayout.addLayout(keyword_row)
        self.textLayout.addWidget(self.cb_recent_logs)
        self.textLayout.addWidget(channel_title)
        self.textLayout.addWidget(guide)
        self.textLayout.addWidget(webhook_label)
        self.textLayout.addWidget(self.webhook_input)
        self.textLayout.addWidget(secret_label)
        self.textLayout.addWidget(self.secret_input)
        self.textLayout.addWidget(self.status_label)

        self.testButton = PushButton(self.tr("发送测试"), self.buttonGroup)
        self.testButton.clicked.connect(self._on_test_clicked)

        self.yesButton.setText(self.tr("保存"))
        self.cancelButton.setText(self.tr("取消"))

        self.buttonLayout.insertWidget(0, self.testButton, 1, Qt.AlignVCenter)
        self.buttonGroup.setMinimumWidth(560)

        self._test_worker: _DingTalkTestWorker | None = None

    def _on_test_clicked(self) -> None:
        if self._test_worker is not None and self._test_worker.isRunning():
            return
        webhook = self.webhook_input.text().strip()
        secret = self.secret_input.text().strip()
        if not webhook:
            self.status_label.setText(self.tr("请先填写 Access Token 或 Webhook 地址"))
            return
        self.testButton.setEnabled(False)
        self.status_label.setText(self.tr("正在发送测试消息..."))
        self._test_worker = _DingTalkTestWorker(webhook, secret, self)
        self._test_worker.finished_result.connect(self._on_test_finished)
        self._test_worker.start()

    def _on_test_finished(self, ok: bool, msg: str) -> None:
        self.testButton.setEnabled(True)
        prefix = "✔ " if ok else "✖ "
        self.status_label.setText(f"{prefix}{msg}")

    def get_settings(self):
        from module.notify import DingTalkSettings

        return DingTalkSettings(
            webhook=self.webhook_input.text().strip(),
            secret=self.secret_input.text().strip(),
            notify_on_complete=self.cb_complete.isChecked(),
            notify_on_error=self.cb_error.isChecked(),
            notify_on_stall=self.cb_stall.isChecked(),
            notify_before_scheduled=self.cb_scheduled.isChecked(),
            notify_on_log_count=self.cb_log_count.isChecked(),
            log_count_threshold=int(self.spin_log_count.value()),
            notify_on_keyword=self.cb_keyword.isChecked(),
            keyword=self.keyword_input.text().strip(),
            include_recent_logs=self.cb_recent_logs.isChecked(),
        )
