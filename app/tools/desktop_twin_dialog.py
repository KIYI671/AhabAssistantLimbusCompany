# coding: utf-8
# 来源：March7thAssistant (https://github.com/moesnow/March7thAssistant)
# 原作者 moesnow 及贡献者，采用 GNU GPL-3.0 许可证。
# 本文件由该项目移植并适配 AALC（原类比：约 40%（结构精简重写，核心逻辑移植）），保留原版权声明。
# 依据 GPL-3.0 第 13 条与 AALC 的 AGPL-3.0 组合，衍生作品沿用 GPL-3.0 授权。
"""桌面分身控制窗口。

从三月七移植并精简：保留会话连接/重连/注销、定向启动分身 AALC、自动登录、
静音/隐藏、错误处理的完整生命周期；去掉自适应按钮栏、主题图标、复杂说明页等装饰。
RDP 原生控件独占一个画面区，按钮放在其下方，避免 Z-order 遮挡。
"""
import os
import tempfile
import time

import win32con
import win32gui
from PySide6.QtCore import QRect, QSize, Qt, QTimer
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLayout,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CheckBox,
    ComboBox,
    PrimaryPushButton,
    PushButton,
    StrongBodyLabel,
    SubtitleLabel,
    isDarkTheme,
    qconfig,
)
from qfluentwidgets import FluentIcon as FIF

from app.language_manager import LanguageManager
from app.tools.desktop_twin_credentials import saved_account
from app.tools.desktop_twin_password_dialog import TwinPasswordDialog
from app.tools.desktop_twin_policy import TwinAuthPolicy
from app.tools.process_audio import ProcessAudioMuter
from app.tools.rdp_control import RdpControl
from module.logger import log
from utils.autorun_guard import restore as restore_autoruns
from utils.autorun_guard import restore_if_needed
from utils.autorun_guard import suppress as suppress_autoruns
from utils.desktop_twin import (
    ScheduledLauncher,
    check_child_available,
    check_parent_session,
    claim_child_session,
    connection_reserved,
    disconnected_child_session,
    logoff_owned_session,
    owned_session_info,
    reserve_connection,
    reserve_disconnected_child,
    session_exists,
)
from utils.desktop_twin_config_sync import reload_config_from_disk
from utils.desktop_twin_support import is_user_admin
from utils.windows_session import child_sessions_enabled, enable_child_sessions, process_session_id, session_info

_CONNECT_TIMEOUT = 90
_LAUNCH_TIMEOUT = 45
_DESKTOP_ASPECT = 16 / 9

# RDP 断开原因码：这几个属于账户验证失败，可通过切换 ForceGuest 修复
_AUTHENTICATION_ERRORS = {519, 2055, 6151}
# 桌面分身排查说明随程序放在 assets/config/，用系统默认程序打开本地文件
_TROUBLESHOOT_FILE = os.path.join("assets", "config", "desktop_twin_help.txt")


class _AspectLayout(QLayout):
    """让画面区保持 16:9 并在剩余空间中居中，不拉伸变形。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._item = None

    def addItem(self, item):
        self._item = item

    def count(self):
        return 0 if self._item is None else 1

    def itemAt(self, index):
        return self._item if index == 0 else None

    def takeAt(self, index):
        item = self.itemAt(index)
        if item is not None:
            self._item = None
        return item

    def minimumSize(self):
        size = self._item.minimumSize() if self._item is not None else QSize()
        return size.grownBy(self.contentsMargins())

    def sizeHint(self):
        return self.minimumSize()

    def setGeometry(self, rect):
        super().setGeometry(rect)
        if self._item is None:
            return
        area = rect.marginsRemoved(self.contentsMargins())
        width, height = area.width(), area.height()
        if width > round(height * _DESKTOP_ASPECT) + 1:
            width = round(height * _DESKTOP_ASPECT)
        elif height > round(width / _DESKTOP_ASPECT) + 1:
            height = round(width / _DESKTOP_ASPECT)
        size = QSize(width, height).expandedTo(self._item.minimumSize())
        self._item.setGeometry(QRect(
            area.x() + (area.width() - size.width()) // 2,
            area.y() + (area.height() - size.height()) // 2,
            size.width(), size.height()))


class DesktopTwinDialog(QDialog):
    """独立的桌面分身控制窗口。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(self.tr("桌面分身"))
        self.setObjectName("desktopTwinDialog")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)
        self.setWindowFlag(Qt.WindowType.WindowMinMaxButtonsHint)
        self.setMinimumSize(720, 500)
        self.resize(1024, 660)

        self._lease = None
        self._child_lease = None
        self._logoff_lease = None
        self._session = None
        self._recovery_session = None
        self._recovery_check_at = 0.0
        self._connected = False
        self._connect_until = None
        self._launcher = None
        self._launch_until = None
        self._replace_assistant = False
        self._quit_until = None
        self._logoff_until = None
        self._auth_policy = TwinAuthPolicy()
        self._force_guest_available = False
        self._error = ""
        # 分身声音由本进程的 RDP 控件在本机播放，隐藏窗口时静音这些会话
        self._audio = ProcessAudioMuter(marker=os.path.join(
            tempfile.gettempdir(), "aalc_desktop_twin_muted"))
        self._audio_check_at = 0.0
        self._audio_error = ""

        # 上次崩溃可能留下最高权限的一次性启动任务，打开窗口时清理掉
        from utils.desktop_twin_support import cleanup_stale_launcher_tasks

        cleanup_stale_launcher_tasks()
        # 上次若在子会话登录窗口期崩溃，自启动抑制可能没恢复，打开窗口时补做。
        self._autorun_suppressed = False
        # explorer 在登录后才重放 Run 项，立刻恢复策略会让 Steam 在进桌面时启动。
        # 与原方案一致：登录成功后延迟 180 秒再恢复；提前退出走 _restore_autoruns。
        self._autorun_restore_timer = QTimer(self, interval=180000)
        self._autorun_restore_timer.setSingleShot(True)
        self._autorun_restore_timer.timeout.connect(self._restore_autoruns)
        restore_if_needed(log)

        self._init_ui()
        # 独立 QDialog 不继承主窗 QSS：qfluentwidgets 会把文字切成主题色，
        # 但窗口背景仍是 Qt 默认白色，深色主题下就变成白底白字。这里让背景跟着主题走。
        self._apply_theme_styles()
        qconfig.themeChanged.connect(self._apply_theme_styles)
        self._timer = QTimer(self, interval=250)
        self._timer.timeout.connect(self._poll)
        self._timer.start()
        self.retranslateUi()
        self._show_screen(False)
        LanguageManager().register_component(self)

    # ---------------------------------------------------------------- UI
    def _apply_theme_styles(self):
        """让独立对话框的背景/边框跟随 qfluentwidgets 全局主题。

        主窗用 MainWindow QSS 设了背景，但 QDialog 不继承；qfluentwidgets 的
        BodyLabel 等文字会随主题变白，深色主题下不放背景就是白底白字。
        背景取自 app/common/theme.py 的主题配色表，避免两套配色。
        """
        from app.common.theme import qss_color, theme_palette
        from app.common.ui_config import get_twin_status_color

        dark = isDarkTheme()
        bg = qss_color(theme_palette(dark).window)
        border = get_twin_status_color(dark, "screen_border")
        screen_bg = get_twin_status_color(dark, "screen_bg")
        # 只设对话框背景和画面框边框，文字颜色交给 qfluentwidgets 自己管
        # （BodyLabel 等已随 qconfig.theme 切换，全局 QLabel 规则反而会覆盖状态点）
        self.setStyleSheet(
            f"DesktopTwinDialog {{ background: {bg}; }}"
            f"QFrame#screenFrame {{ border: 1px solid {border}; background: {screen_bg}; }}"
        )
        # 状态点颜色也在 retranslateUi 设置，但主线程主题切换只发 themeChanged；
        # 这里顺带刷新，避免切主题后状态点沿用旧配色。
        self._refresh_indicator()

    def _refresh_indicator(self):
        """按当前连接状态与主题刷新状态点颜色。"""
        from app.common.ui_config import get_twin_status_color

        connecting = bool(self._connect_until)
        state = "connected" if self._connected else ("connecting" if connecting else "idle")
        color = get_twin_status_color(isDarkTheme(), state)
        self._indicator.setStyleSheet(
            f"QLabel {{ background: {color}; border-radius: 5px; }}")

    def _init_ui(self):
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 12, 16, 12)
        root.setSpacing(10)

        self._intro = QWidget(self)
        intro = QVBoxLayout(self._intro)
        intro.setContentsMargins(8, 8, 8, 8)
        intro.setSpacing(12)
        self._title = SubtitleLabel(self._intro)
        self._desc = BodyLabel(self._intro)
        self._desc.setWordWrap(True)
        intro.addWidget(self._title)
        intro.addWidget(self._desc)

        self._tips = BodyLabel(self._intro)
        self._tips.setWordWrap(True)
        intro.addWidget(self._tips)

        # 游戏互斥提示单独一行、加大加粗，避免被上面的说明淹没
        self._game_warning = StrongBodyLabel(self._intro)
        self._game_warning.setWordWrap(True)
        warning_font = self._game_warning.font()
        # 默认字体用像素尺寸（pointSize 为 -1），必须用 pixelSize 才真能加大
        warning_font.setPixelSize(max(warning_font.pixelSize(), 14) + 4)
        warning_font.setBold(True)
        self._game_warning.setFont(warning_font)
        intro.addWidget(self._game_warning)

        # 任务完成后自动注销分身（默认关）；开关读写共享 config，分身侧据此判断。
        from module.config import cfg

        self._auto_logoff_check = CheckBox(self._intro)
        self._auto_logoff_check.setChecked(bool(cfg.get_value("desktop_twin_auto_logoff", False)))
        self._auto_logoff_check.toggled.connect(self._on_auto_logoff_changed)
        intro.addWidget(self._auto_logoff_check)

        intro.addStretch(1)
        root.addWidget(self._intro, 1)

        # 画面区：RDP 原生控件独占，周围不放其它 Qt 控件
        self._screen = QWidget(self)
        screen_layout = _AspectLayout(self._screen)
        screen_layout.setContentsMargins(0, 0, 0, 0)
        self._screenFrame = QFrame(self._screen)
        self._screenFrame.setObjectName("screenFrame")
        frame_layout = QVBoxLayout(self._screenFrame)
        frame_layout.setContentsMargins(1, 1, 1, 1)
        self._rdp = RdpControl(self._screenFrame)
        self._rdp.setMinimumSize(480, 270)
        self._rdp.hide()
        frame_layout.addWidget(self._rdp)
        screen_layout.addWidget(self._screenFrame)
        self._screen.hide()
        root.addWidget(self._screen, 1)

        # 错误提示放在按钮栏上方，连接后也能看到（说明页在连接后会隐藏）
        self._error_label = BodyLabel(self)
        self._error_label.setWordWrap(True)
        self._error_label.hide()
        root.addWidget(self._error_label)

        # 错误排查入口：验证类错误显示「调整并重试」，其余显示排查文档链接
        self._error_actions = QWidget(self)
        error_actions_layout = QHBoxLayout(self._error_actions)
        error_actions_layout.setContentsMargins(0, 0, 0, 0)
        error_actions_layout.setSpacing(8)
        self._error_docs_button = PushButton(FIF.HELP, "", self._error_actions)
        error_actions_layout.addWidget(self._error_docs_button)
        self._fix_auth_button = PushButton(self._error_actions)
        self._fix_auth_button.setAutoDefault(False)
        error_actions_layout.addWidget(self._fix_auth_button)
        error_actions_layout.addStretch(1)
        self._error_actions.hide()
        root.addWidget(self._error_actions)

        # 按钮栏
        self._bar = QWidget(self)
        bar = QHBoxLayout(self._bar)
        bar.setContentsMargins(0, 0, 0, 0)
        bar.setSpacing(10)
        self._indicator = QLabel(self._bar)
        self._indicator.setFixedSize(10, 10)
        bar.addWidget(self._indicator)
        self._status = BodyLabel(self._bar)
        self._status.setWordWrap(True)
        bar.addWidget(self._status, 1)

        from utils.desktop_twin_paths import current_resolution, resolution_options
        self._resolution_combo = ComboBox(self._bar)
        for label in resolution_options():
            self._resolution_combo.addItem(label)
        self._resolution_combo.setCurrentText(current_resolution())
        self._resolution_combo.setFixedWidth(140)
        self._resolution_combo.setFixedHeight(38)
        self._resolution_combo.currentTextChanged.connect(self._on_resolution_changed)
        bar.addWidget(self._resolution_combo)

        self._credentials_button = PushButton(FIF.FINGERPRINT, "", self._bar)
        self._connect_button = PrimaryPushButton(self._bar)
        self._assistant_button = PushButton(self._bar)
        self._mute_button = PushButton(self._bar)
        self._mute_button.setCheckable(True)
        self._hide_button = PushButton(FIF.HIDE, "", self._bar)
        self._logoff_button = PushButton(FIF.POWER_BUTTON, "", self._bar)
        for button in (self._credentials_button, self._connect_button, self._assistant_button,
                       self._mute_button, self._hide_button, self._logoff_button):
            button.setFixedHeight(38)
            bar.addWidget(button)

        self._error_docs_button.clicked.connect(self._open_troubleshoot)
        self._fix_auth_button.clicked.connect(self._fix_auth_policy)
        self._credentials_button.clicked.connect(self._manage_credentials)
        self._connect_button.clicked.connect(self._toggle_connection)
        self._assistant_button.clicked.connect(self._open_assistant)
        self._mute_button.clicked.connect(self._toggle_mute)
        self._hide_button.clicked.connect(self.hide)
        self._logoff_button.clicked.connect(self._request_logoff)
        root.addWidget(self._bar)

    def _on_resolution_changed(self, value):
        from utils.desktop_twin_paths import set_resolution
        try:
            set_resolution(value)
            # 成功提示走状态栏，不走 _show_error（它会弹出"查看排查方法"按钮）
            self._status.setText(self.tr("分辨率已设为 {value}，下次启动分身生效").format(value=value))
        except Exception as error:
            self._show_error(error)

    def _on_auto_logoff_changed(self, checked):
        from module.config import cfg

        cfg.set_value("desktop_twin_auto_logoff", bool(checked))

    def retranslateUi(self):
        self.setWindowTitle(self.tr("桌面分身"))
        self._resolution_combo.setToolTip(self.tr("分身桌面分辨率，下次启动分身生效"))
        self._title.setText(self.tr("桌面分身（实验性）"))
        self._desc.setText(self.tr(
            "在独立的 Windows 桌面中运行 AALC 和游戏，任务期间不占用你的鼠标和键盘。"
        ))
        self._tips.setText(self.tr(
            "桌面分身会在本机用你的 Windows 账户再登录一个独立桌面，游戏和 AALC 在里面运行，\n"
            "不占用你当前的鼠标键盘。需要 Windows 专业版/企业版，账户需设置登录密码。\n"
            "首次使用需管理员权限开启本地子会话；打过 RDPWrap 等远程桌面补丁的系统可能无法使用。"
        ))
        self._game_warning.setText(self.tr(
            "注意：分身里启动游戏会关闭主桌面的游戏，两边不能同时玩，请分时复用。"
        ))
        self._auto_logoff_check.setText(self.tr("任务完成后自动注销分身"))
        self._auto_logoff_check.setToolTip(self.tr(
            "全部任务结束、运行进度写入配置后，自动关闭分身桌面。下次使用需重新启动分身。"
        ))
        self._credentials_button.setText(self.tr("自动登录"))
        self._credentials_button.setToolTip(self.tr("自动登录"))

        connecting = bool(self._connect_until)
        self._connect_button.setVisible(not (self._connected or self._quit_until or self._logoff_until))
        self._connect_button.setText(
            self.tr("取消连接") if connecting else
            self.tr("重新连接") if (self._session or self._recovery_session) else self.tr("启动分身")
        )
        self._connect_button.setEnabled(not self._quit_until and not self._logoff_until)

        self._assistant_button.setText(self.tr("打开 AALC"))
        self._assistant_button.setVisible(self._connected)
        muted = self._mute_button.isChecked()
        self._mute_button.setText(self.tr("声音关闭") if muted else self.tr("声音开启"))
        self._mute_button.setIcon(FIF.MUTE if muted else FIF.VOLUME)
        self._mute_button.setToolTip(self.tr("取消静音") if muted else self.tr("静音"))
        self._mute_button.setVisible(self._connected)
        self._hide_button.setText(self.tr("隐藏"))
        self._hide_button.setToolTip(self.tr("隐藏此窗口并静音分身，分身继续在后台运行。可从工具箱重新打开"))
        self._hide_button.setVisible(self._connected)
        self._logoff_button.setText(self.tr("注销分身"))
        self._logoff_button.setVisible(self._session is not None or self._recovery_session is not None)
        self._logoff_button.setEnabled(not self._logoff_until)

        self._refresh_indicator()
        self._indicator.setToolTip(self._status_text())

        if self._error:
            self._error_label.setText(self._error)
            self._error_label.show()
        else:
            self._error_label.hide()
        # 有恢复记录时也能从这里把 ForceGuest 还原回去（注销后停在 0 的补救入口）
        can_restore = False
        if not self._force_guest_available:
            try:
                can_restore = self._auth_policy.restore_available
            except Exception:
                can_restore = False
        self._restore_auth_available = can_restore
        # 验证类错误给「调整并重试」，其它错误给本地排查说明；
        # 没有错误但有恢复记录时也显示区域，供用户还原 ForceGuest。
        self._error_actions.setVisible(bool(self._error) or can_restore)
        self._error_docs_button.setText(self.tr("查看排查方法"))
        self._error_docs_button.setToolTip(self.tr("打开桌面分身排查说明"))
        self._error_docs_button.setVisible(bool(self._error) and not self._force_guest_available)
        self._fix_auth_button.setText(
            self.tr("调整并重试") if self._force_guest_available else self.tr("恢复验证设置")
        )
        self._fix_auth_button.setVisible(self._force_guest_available or can_restore)
        self._status.setText(self._status_text())

    def _status_text(self):
        if self._connect_until:
            return self.tr("正在连接分身，首次登录可能需要几分钟……")
        if self._connected:
            return self.tr("分身已连接，窗口可最小化，任务会继续运行")
        if self._session or self._recovery_session:
            return self.tr("分身连接已断开，可重新连接或注销")
        return self.tr("尚未启动分身")

    def _show_screen(self, visible):
        self._intro.setVisible(not visible)
        self._screen.setVisible(visible)
        # RDP 是原生子窗口：外层容器显示不代表它显示，必须显式 setVisible，
        # 否则画面区只剩 _screenFrame 的黑底（表现为"已连接但一直黑屏"）。
        self._rdp.setVisible(visible)
        if visible:
            # prepare() 在窗口隐藏时执行，原生子窗口尺寸停在最小尺寸；
            # 显示后强制走一遍布局并同步 RDP 窗口，否则画面只占左上角一小块。
            self.layout().activate()
            QTimer.singleShot(0, self._rdp.sync_size)
            QTimer.singleShot(100, self._rdp.sync_size)
        self.retranslateUi()

    def _show_error(self, text, *, rdp_code=None, authentication_cancelled=False):
        self._error = str(text)
        self._error_doc_section = "rdp-516" if rdp_code == 516 else None
        self._force_guest_available = False
        self._restore_auth_available = False
        if rdp_code in _AUTHENTICATION_ERRORS or authentication_cancelled:
            try:
                self._force_guest_available = self._auth_policy.guest_only()
            except Exception as exc:
                # 策略读取失败只影响辅助修复，保留原来的连接错误和手动重试入口。
                log.warning(f"桌面分身：无法检查 ForceGuest 策略：{exc}")
        if self._error:
            log.warning(f"桌面分身：{self._error}")
        self.retranslateUi()

    def _fix_auth_policy(self):
        """把「仅来宾」验证改为「经典」；有恢复记录时点这里还原。"""
        if self._connect_until or self._connected or self._quit_until or self._logoff_until:
            return
        if not self._force_guest_available and getattr(self, "_restore_auth_available", False):
            try:
                self._auth_policy.restore()
                self._show_error("")
                log.info("桌面分身：已恢复原账户验证设置")
            except Exception as exc:
                self._show_error(self.tr("恢复账户验证设置失败：{error}").format(error=exc))
            return
        if not self._force_guest_available:
            return
        # 按钮文案已说明系统范围的影响，点击即为本次修改的确认。
        self._force_guest_available = False
        self.retranslateUi()
        try:
            changed = self._auth_policy.use_classic()
        except PermissionError:
            self._show_error(self.tr("无法调整账户验证设置，请以管理员身份运行 AALC；若电脑受组织管理，请联系管理员。"))
            return
        except Exception as exc:
            self._show_error(self.tr("无法调整账户验证设置：{error}").format(error=exc))
            return
        if changed:
            log.info("桌面分身：经用户确认，将 ForceGuest 从 1 调整为 0，已保存恢复记录")
        self._toggle_connection()

    def _open_troubleshoot(self):
        """用系统默认程序打开本地的桌面分身排查说明。"""
        path = os.path.abspath(_TROUBLESHOOT_FILE)
        if not os.path.isfile(path):
            self._show_error(self.tr("找不到排查说明文件：{path}").format(path=path))
            return
        try:
            os.startfile(path)
        except Exception as exc:
            self._show_error(self.tr("无法打开排查说明：{error}").format(error=exc))

    # ---------------------------------------------------------------- 静音
    def _toggle_mute(self, checked):
        if checked:
            muted = self._mute_audio()
            if not muted and self._audio.muting:
                muted = not self._restore_audio()
        else:
            muted = not self._restore_audio()
        self._mute_button.setChecked(muted)
        self.retranslateUi()

    def _mute_audio(self) -> bool:
        try:
            self._audio.mute()
            return True
        except Exception as error:
            self._audio_failed(error)
            return False

    def _restore_audio(self) -> bool:
        try:
            self._audio.restore()
            return True
        except Exception as error:
            self._audio_failed(error)
            return False

    def _check_audio(self, now):
        if now < self._audio_check_at:
            return
        self._audio_check_at = now + 1
        try:
            if self._audio.muting:
                self._audio.mute()
            elif self._audio.stale and self._connected and self.isVisible():
                self._audio.clear_stale()
        except Exception as error:
            self._audio_failed(error)

    def _audio_failed(self, error):
        if str(error) != self._audio_error:
            self._audio_error = str(error)
            log.warning(f"桌面分身：无法切换分身声音（{error}）")

    def _show_in_taskbar(self):
        """分身窗口归属于主窗口，默认没有任务栏按钮，最小化后只会缩成屏幕左下角的小标题栏。"""
        try:
            hwnd = int(self.winId())
            style = win32gui.GetWindowLong(hwnd, win32con.GWL_EXSTYLE)
            if not style & win32con.WS_EX_APPWINDOW:
                win32gui.SetWindowLong(hwnd, win32con.GWL_EXSTYLE, style | win32con.WS_EX_APPWINDOW)
        except Exception:
            pass

    def showEvent(self, event):
        super().showEvent(event)
        # closeEvent 在无会话时会 stop 定时器；从工具箱再次打开必须重启，
        # 否则连接轮询/注销/静音/恢复检测全部停摆，表现为"重开后按钮失灵"。
        self._timer.start()
        self._show_in_taskbar()
        self._recovery_check_at = 0.0
        self._refresh_recovery_session()
        if not self._mute_button.isChecked() and not self._restore_audio():
            self._mute_button.setChecked(True)
            self.retranslateUi()

    def hideEvent(self, event):
        super().hideEvent(event)
        # 隐藏（含最小化）时静音，避免看不到画面却一直在出声
        if self._session is not None or self._connect_until:
            self._mute_audio()

    # ---------------------------------------------------------------- 凭据
    def _manage_credentials(self):
        try:
            account = saved_account()
        except Exception as error:
            self._show_error(error)
            return
        box = TwinPasswordDialog(account, self)
        if box.exec():
            self._show_error("")

    # ---------------------------------------------------------------- 连接
    def _refresh_recovery_session(self):
        if self._lease is not None or self._session is not None or self._connect_until or self._logoff_until:
            return
        candidate = None
        try:
            # 用 OpenMutex 探测即可：CreateMutex 会真的占用命名锁，多次启停时
            # 句柄泄漏会让下一次启动被误判成"另一个AALC正在使用桌面分身"。
            if not connection_reserved():
                candidate = disconnected_child_session()
                if candidate and connection_reserved(candidate.session_id):
                    candidate = None
        except Exception:
            candidate = None
        if candidate != self._recovery_session:
            self._recovery_session = candidate
            self.retranslateUi()

    def _toggle_connection(self):
        if self._quit_until or self._logoff_until:
            return
        self._show_error("")
        if self._connect_until:
            if self._rdp.logged_on and self._rdp.error is None:
                self._poll_connection(time.monotonic())
            else:
                self._cancel_connection()
            return
        if self._session is None and self._recovery_session is None:
            self._refresh_recovery_session()
            if self._recovery_session is not None:
                return
        try:
            if self._session is None:
                check_parent_session()
                if self._recovery_session is not None:
                    self._lease = reserve_disconnected_child(self._recovery_session)
                else:
                    check_child_available()
                    self._lease = reserve_connection()
            elif owned_session_info(self._session) is None:
                raise RuntimeError(self.tr("会话身份已变化，请在 Windows 中检查分身"))
            self._rdp.prepare()
            if not child_sessions_enabled():
                if not is_user_admin():
                    raise RuntimeError(self.tr("请以管理员身份运行 AALC"))
                answer = QMessageBox.question(
                    self, self.tr("开启本地子会话"),
                    self.tr("桌面分身依赖 Windows 的本地子会话功能。开启后这项系统设置会一直保留，关闭分身也不会自动还原。\n是否开启？"),
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                )
                if answer != QMessageBox.StandardButton.Yes:
                    self._cancel_connection()
                    return
                enable_child_sessions()
            if self._session is None and self._recovery_session is None:
                check_child_available()
                self._login_started_at = session_info(process_session_id()).current_time
            self._mute_button.setChecked(False)
            self._restore_audio()
            self._show_screen(True)
            # 全新子会话：RDP 连接会让 explorer 登录并重放 Run 自启动项。
            # 先临时禁用，避免 Steam -silent 抢占/杀掉主桌面 Steam；登录
            # 完成后恢复。重连已有会话时 explorer 早已登录，不需要抑制。
            if self._session is None and self._recovery_session is None:
                failures = suppress_autoruns()
                self._autorun_suppressed = True
                for failure in failures:
                    log.warning(f"桌面分身：抑制登录自启动失败：{failure}")
            self._connect_until = time.monotonic() + _CONNECT_TIMEOUT
            self._rdp.connect_child()
        except Exception as error:
            self._cancel_connection()
            self._show_error(error)
        self.retranslateUi()

    def _restore_autoruns(self):
        """恢复子会话登录窗口期的自启动抑制，幂等。"""
        self._autorun_restore_timer.stop()
        if not self._autorun_suppressed:
            return
        self._autorun_suppressed = False
        for failure in restore_autoruns():
            log.warning(f"桌面分身：恢复登录自启动失败：{failure}")

    def _cancel_connection(self):
        self._connect_until = None
        self._connected = False
        self._restore_autoruns()
        try:
            self._rdp.dispose()
        except Exception as error:
            log.warning(f"桌面分身：断开 RDP 时出错 {error}")
        if self._session is None:
            for attr in ("_child_lease", "_lease"):
                lease = getattr(self, attr)
                if lease is not None:
                    lease.Close()
                    setattr(self, attr, None)
            # 手动静音只属于本次会话，否则下次启动分身会默认没声音
            self._mute_button.setChecked(False)
            self._restore_audio()
        self._show_screen(False)
        self._recovery_check_at = 0.0
        self._refresh_recovery_session()
        self.retranslateUi()

    def _poll_connection(self, now):
        rdp_code = self._rdp.error
        if rdp_code is not None:
            error = self.tr("分身连接失败（RDP {code}）").format(code=rdp_code)
        elif self._rdp.logged_on:
            first = self._session is None
            try:
                identity = self._session or self._recovery_session
                if identity is None:
                    identity = claim_child_session(self._login_started_at)
                else:
                    info = owned_session_info(identity)
                    if info is None:
                        raise RuntimeError(self.tr("会话身份已变化，请在 Windows 中检查分身"))
                    if not info.active:
                        if now < self._connect_until:
                            return
                        raise RuntimeError(self.tr("连接分身超时"))
                if first:
                    self._child_lease = reserve_connection(identity.session_id)
                    self._session = identity
                    self._replace_assistant = self._recovery_session is not None
                    self._recovery_session = None
            except Exception as exc:
                error = exc
            else:
                self._connect_until = None
                self._connected = True
                # explorer 登录后才重放 Run 项，此时恢复会让 Steam 在进桌面时被拉起。
                # 延迟 180 秒再恢复（原方案的 AutorunRestore），覆盖 explorer 的登录回放窗口。
                if self._autorun_suppressed:
                    self._autorun_restore_timer.start()
                    log.info("桌面分身：自启动抑制将在 180 秒后恢复")
                log.info(f"桌面分身已连接：会话 {identity.session_id}")
                if first or self._replace_assistant:
                    self._open_assistant()
                self.retranslateUi()
                return
        elif now >= self._connect_until:
            error = self.tr("连接分身超时")
        else:
            return
        # Windows 可能在控件内部反复提示凭据错误，直到用户取消才回报 RDP 1。
        # 只在尚未完成登录时认定为用户取消认证。
        authentication_cancelled = rdp_code == 1 and not self._rdp.logged_on
        self._cancel_connection()
        self._show_error(error, rdp_code=rdp_code,
                         authentication_cancelled=authentication_cancelled)

    # ---------------------------------------------------------------- 分身内 AALC
    def _contact_assistant(self, args=None):
        """探测分身中的 AALC 是否已启动；传入 args 则顺便下发命令。

        #1065 的实例转发改成了按安装目录 + Windows 会话 ID 隔离的命名管道，
        直接按目标会话探测即可，不需要端口扫描，也不会误伤同端口的无关程序。
        """
        if self._session is None:
            return False
        if owned_session_info(self._session) is None:
            return False
        # 源码运行时 __file__ 在 app/tools/ 下，必须回退到项目根的 main.py，
        # 否则 pipe 名与 main.py 绑定的不一致，45 秒后误杀分身 AALC。
        # 打包版 resolve_install_dir 走 sys.executable，不依赖 main_file。
        import sys
        from pathlib import Path

        from module.system.instance_ipc import (
            get_instance_ipc_config,
            resolve_install_dir,
            send_args_to_existing_instance,
        )

        main_file = (
            sys.executable
            if getattr(sys, "frozen", False)
            else str(Path(__file__).resolve().parents[2] / "main.py")
        )
        address, family = get_instance_ipc_config(
            resolve_install_dir(main_file=main_file),
            session_id=self._session.session_id,
        )
        return send_args_to_existing_instance(address, list(args or []), family=family, timeout=0.5)

    def _open_assistant(self):
        if not self._connected or self._launcher or self._launch_until or self._quit_until or self._logoff_until:
            return
        self._show_error("")
        try:
            if self._child_lease is None:
                self._child_lease = reserve_connection(self._session.session_id)
            if not self._contact_assistant():
                self._replace_assistant = False
                self._launcher = ScheduledLauncher()
                self._launcher.start(self._session)
                self._launch_until = time.monotonic() + _LAUNCH_TIMEOUT
        except Exception as error:
            self._finish_launch()
            self._show_error(error)
        self.retranslateUi()

    def _poll_assistant_launch(self, now):
        ready = self._contact_assistant()
        if self._launcher is not None and ready:
            self._finish_launch()
        elif self._launcher is None and not ready:
            self._launch_until = None
            self._open_assistant()
        elif now >= self._launch_until:
            self._finish_launch(cancel=True)
            self._show_error(self.tr("等待分身中的 AALC 启动超时，请点“打开 AALC”重试"))

    def _finish_launch(self, *, cancel=False):
        launcher = self._launcher
        self._launcher = None
        self._launch_until = None
        if launcher is None:
            return
        try:
            if cancel:
                launcher.cancel_launch()
        finally:
            launcher.remove_registration()

    # ---------------------------------------------------------------- 注销
    def _ask_logoff(self):
        """用独立确认框：遮罩式 MessageBox 会被 RDP 原生画面挡住。"""
        box = QMessageBox(self)
        box.setWindowTitle(self.tr("注销桌面分身？"))
        box.setText(self.tr(
            "分身中的 AALC 和游戏会立即关闭，其中未保存的内容将丢失。\n"
            "只是不想看到这个窗口的话，选择“隐藏”，分身会在后台继续运行。"
        ))
        logoff = box.addButton(self.tr("注销分身"), QMessageBox.ButtonRole.AcceptRole)
        box.addButton(self.tr("隐藏"), QMessageBox.ButtonRole.ActionRole)
        cancel = box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(cancel)
        box.exec()
        clicked = box.clickedButton()
        box.deleteLater()
        if clicked is logoff:
            return "logoff"
        if clicked is cancel:
            return None
        return "hide"

    def _request_logoff(self):
        if self._session is not None:
            self.close()
            return
        if self._recovery_session is not None and not self._connect_until and not self._logoff_until:
            # 残留会话恢复态也要确认：这条路径不经过 closeEvent，之前会直接注销。
            answer = self._ask_logoff()
            if answer is None:
                return
            if answer == "hide":
                self.hide()
                return
            try:
                self._logoff_lease = reserve_disconnected_child(self._recovery_session)
            except Exception as error:
                self._show_error(error)
                self._refresh_recovery_session()
                return
            self._start_logoff()

    def _release_logoff_lease(self):
        if self._logoff_lease is not None:
            self._logoff_lease.Close()
            self._logoff_lease = None
        self._recovery_check_at = 0.0
        self._refresh_recovery_session()

    def _start_logoff(self, *, notify_assistant=True):
        self._finish_launch(cancel=True)
        self._show_error("")
        # 先通知分身 AALC 正常退出，最多等 12 秒再注销，避免打断正在跑的任务。
        # 移植自三月七的 quit-desktop-twin 握手。
        if (notify_assistant and self._session is not None
                and self._contact_assistant(["--desktop-twin-quit"])):
            self._quit_until = time.monotonic() + 12
            log.info("桌面分身：已通知分身 AALC 退出，等待最多 12 秒后注销")
            self.retranslateUi()
            return
        self._quit_until = None
        try:
            identity = self._session or self._recovery_session
            if identity is None:
                self._cancel_connection()
                return
            if not logoff_owned_session(identity) and session_exists(identity):
                raise RuntimeError(self.tr("会话身份已变化，请在 Windows 中检查分身"))
            self._logoff_until = time.monotonic() + 20
        except Exception as error:
            self._release_logoff_lease()
            self._show_error(error)
        self.retranslateUi()

    def _poll_logoff(self, now):
        try:
            gone = not session_exists(self._session or self._recovery_session)
        except Exception:
            if now < self._logoff_until:
                return
            gone = False
        if not gone and now < self._logoff_until:
            return
        self._logoff_until = None
        self._release_logoff_lease()
        if not gone:
            self._show_error(self.tr("等待分身注销超时"))
            return
        self._show_error("")
        self._session = None
        self._recovery_session = None
        self._cancel_connection()
        # 分身会话已结束：把分身写盘的镜牢统计同步回主桌面内存并固化，
        # 否则主桌面下次保存会用旧对象覆盖分身刚写的统计。
        reload_config_from_disk()
        self.retranslateUi()

    # ---------------------------------------------------------------- 定时轮询
    def _poll(self):
        now = time.monotonic()
        try:
            if self._logoff_until:
                self._poll_logoff(now)
                return
            if self._quit_until:
                # 等分身 AALC 正常退出（最多 12 秒），然后才真正注销。
                assistant_gone = not self._contact_assistant()
                if assistant_gone or now >= self._quit_until:
                    self._quit_until = None
                    self._start_logoff(notify_assistant=False)
                return
            if self._connect_until:
                self._poll_connection(now)
            elif self._connected and self._rdp.error is not None:
                self._cancel_connection()
            if self._launch_until and not self._quit_until:
                self._poll_assistant_launch(now)
            elif self._session and not self._connected and not self._connect_until and not session_exists(self._session):
                self._finish_launch(cancel=True)
                self._replace_assistant = False
                self._session = None
                self._cancel_connection()
                # 分身会话已消失（含任务完成后自动注销）：同步统计并固化。
                reload_config_from_disk()
            elif self._session is None and self.isVisible() and now >= self._recovery_check_at:
                # 注销是异步的：刚注销完仍可能短暂显示为已断开的旧会话，
                # 每秒刷新一次才能及时清掉过期的恢复候选，让下一次"启动分身"直接生效。
                self._recovery_check_at = now + 1.0
                self._refresh_recovery_session()
            self._check_audio(now)
        except Exception as error:
            if str(error) != self._error:
                self._show_error(error)

    def closeEvent(self, event):
        if self._quit_until or self._logoff_until:
            event.ignore()
            return
        if self._connect_until and self._rdp.logged_on and self._rdp.error is None:
            self._poll_connection(time.monotonic())
        if self._session is None:
            self._timer.stop()
            self._cancel_connection()
            self._restore_audio()
            # 关闭前若有已结束的分身写入统计，同步回内存并固化，
            # 避免 atexit flush 把主桌面的旧内存值写回磁盘。
            reload_config_from_disk()
            event.accept()
            return
        event.ignore()
        choice = self._ask_logoff()
        if choice == "hide":
            self.hide()
        elif choice == "logoff":
            self._start_logoff()
