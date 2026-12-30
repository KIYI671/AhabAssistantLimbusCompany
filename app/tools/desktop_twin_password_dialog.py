# 来源：March7thAssistant (https://github.com/moesnow/March7thAssistant)
# 原作者 moesnow 及贡献者，采用 GNU GPL-3.0 许可证。
# 本文件由该项目移植并适配 AALC（原类比：92%），保留原版权声明。
# 依据 GPL-3.0 第 13 条与 AALC 的 AGPL-3.0 组合，衍生作品沿用 GPL-3.0 授权。
"""在分身窗口管理当前 Windows 用户的分身专用凭据。"""

from PySide6.QtCore import QPoint, QPropertyAnimation, Qt, QTimer
from PySide6.QtWidgets import QApplication, QSizePolicy, QVBoxLayout
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    IconWidget,
    InfoBarIcon,
    InfoBarPosition,
    LineEdit,
    MessageBoxBase,
    PasswordLineEdit,
    SubtitleLabel,
    setCustomStyleSheet,
)

from app.card.messagebox_custom import BaseInfoBar
from app.common.theme import render_qss_pair, theme_palette
from app.language_manager import LanguageManager
from app.tools import desktop_twin_credentials as credentials


class _InlineInfoBar(BaseInfoBar):
    def __init__(self, parent):
        super().__init__(
            InfoBarIcon.SUCCESS, "", "", orient=Qt.Vertical, position=InfoBarPosition.NONE,
            isClosable=False, duration=-1, parent=parent,
        )
        # 常驻提示无需淡出，避免与对话框的阴影效果叠加。
        self.opacityEffect.setEnabled(False)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.contentLabel.show()
        self.contentLabel.setWordWrap(True)
        self.contentLabel.setMinimumHeight(20)
        # 默认图标固定为 36px，换用居中小图标，让提示条随文字行数增高。
        self.iconWidget.hide()
        self._symbol = IconWidget(self.icon, self)
        self._symbol.setFixedSize(16, 16)
        self.hBoxLayout.insertWidget(0, self._symbol, 0, Qt.AlignVCenter)
        self.hBoxLayout.setContentsMargins(9, 4, 0, 4)
        self.textLayout.setContentsMargins(8, 0, 0, 0)
        self.textLayout.setSpacing(0)

    def setMessage(self, icon, content):
        if icon != self.icon:
            self.icon = icon
            self._symbol.setIcon(icon)
            self.setProperty("type", icon.value)
            self.style().unpolish(self)
            self.style().polish(self)
        self.content = content
        self._adjustText()

    def _adjustText(self):
        # 让 Qt 按表单实际宽度换行，避免浮动提示的按字符断行和 adjustSize() 改变条宽。
        self.contentLabel.setText(self.content)


class TwinPasswordDialog(MessageBoxBase):
    def __init__(self, saved_account, parent):
        super().__init__(parent)
        self.setObjectName("twinPasswordDialog")
        self._title = SubtitleLabel(self.widget)
        self.viewLayout.addWidget(self._title)
        self.widget.setMinimumWidth(400)

        self.viewLayout.setSpacing(8)
        form = QVBoxLayout()
        form.setSpacing(4)
        self.account_label = BodyLabel(self.widget)
        form.addWidget(self.account_label)
        self.account = LineEdit(self.widget)
        light_qss, dark_qss = render_qss_pair(
            "LineEdit:read-only { background-color: $surface_subtle; color: $text_secondary; }"
        )
        setCustomStyleSheet(self.account, light_qss, dark_qss)
        self.account_label.setBuddy(self.account)
        form.addWidget(self.account)
        self.password = PasswordLineEdit(self.widget)
        self.password_label = BodyLabel(self.widget)
        self.password_label.setContentsMargins(0, 4, 0, 0)
        self.password_label.setBuddy(self.password)
        form.addWidget(self.password_label)
        form.addWidget(self.password)
        self._password_shake = QPropertyAnimation(self.password, b"pos", self)
        self._password_shake.setDuration(260)
        self._password_shake.finished.connect(form.invalidate)
        self.viewLayout.addLayout(form)
        self._password_form = form

        self.hint = CaptionLabel(self.widget)
        self.hint.setTextColor(
            theme_palette(False).text_muted, theme_palette(True).text_muted
        )
        self.hint.setWordWrap(True)
        self.feedback = _InlineInfoBar(self.widget)
        self.viewLayout.addWidget(self.feedback)
        self.viewLayout.addWidget(self.hint)

        self._set_mode(saved_account)
        LanguageManager().register_component(self)

    def retranslateUi(self):
        title = self.tr("自动登录")
        self.setWindowTitle(title)
        self._title.setText(title)
        self.account_label.setText(self.tr("Windows 账户"))
        self.account.setAccessibleName(self.account_label.text())
        self.account.setPlaceholderText(self.tr("MicrosoftAccount\\邮箱 或 计算机名\\用户名"))
        self.account.setToolTip(self.account.placeholderText())
        self.password.setPlaceholderText(self.tr("请输入 Windows 账户密码"))
        self.password_label.setText(self.tr("账户密码"))
        self.hint.setText(self.tr("若保存的密码有误，启动分身时仍会要求输入"))
        self.cancelButton.setText(self.tr("关闭"))
        self.yesButton.setText(self.tr("删除密码") if self._saved_account is not None else self.tr("保存密码"))
        if not self.feedback.isHidden() and self.feedback.icon != InfoBarIcon.ERROR:
            self._show_feedback(self.feedback.icon)

    def _set_mode(self, saved_account, fallback_account=""):
        self._saved_account = saved_account
        saved = saved_account is not None
        name = saved_account if saved else fallback_account or credentials.current_account()
        self.account.setText(name)
        self.account.setReadOnly(saved)
        # setText 同时清空撤销历史，删除密码后无法从输入框恢复旧值。
        self.password.setText("")
        self.password.setPasswordVisible(False)
        self.password.setVisible(not saved)
        self.password_label.setVisible(not saved)
        self.yesButton.setDefault(not saved)
        self.cancelButton.setDefault(saved)
        self._show_feedback(InfoBarIcon.SUCCESS if saved else None)
        if saved:
            self.cancelButton.setFocus()
        else:
            (self.password if name else self.account).setFocus()
        self.retranslateUi()

    def _show_feedback(self, icon, message=""):
        if icon == InfoBarIcon.SUCCESS:
            message = self.tr("已保存分身密码")
        elif icon == InfoBarIcon.WARNING:
            message = self.tr("分身凭据已在其他位置更改，请核对后再操作。")

        if icon is not None:
            self.feedback.setMessage(icon, message)
        self.feedback.setVisible(icon is not None)
        self.hint.setVisible(icon in (None, InfoBarIcon.SUCCESS))

    def accept(self):
        """主按钮在当前窗口应用操作，关闭由次要按钮处理。"""
        if self._saved_account is None and not self.password.text():
            self._show_feedback(None)
            self.password.setFocus()
            self._password_shake.stop()
            # 让表单先恢复输入框的位置，连续点击时从同一位置开始。
            self._password_form.invalidate()
            self.widget.layout().activate()
            origin = self.password.pos()
            self._password_shake.setKeyValues([
                (t, origin + QPoint(dx, 0))
                for t, dx in ((0, 0), (0.15, -6), (0.35, 6), (0.55, -4), (0.75, 3), (1, 0))
            ])
            self._password_shake.start()
            return
        name = self.account.text().strip()
        try:
            saved_account, applied = credentials.change_credential(self._saved_account, name, self.password.text())
        except (ValueError, RuntimeError) as exc:
            self._show_feedback(InfoBarIcon.ERROR, str(exc))
            return
        self._set_mode(saved_account, name)
        if not applied:
            self._show_feedback(InfoBarIcon.WARNING)
        if saved_account is not None:
            # 刚保存或刷新出了其他账户，双击的第二下都不应删除这条凭据。
            self.yesButton.setEnabled(False)
            QTimer.singleShot(QApplication.doubleClickInterval(), self.yesButton, lambda: self.yesButton.setEnabled(True))

    def done(self, result):
        LanguageManager().unregister_component(self)
        self.password.setText("")
        self.widget.setEnabled(False)
        super().done(result)
