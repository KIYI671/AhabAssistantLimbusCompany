"""切磋啄春特训：AALC「小工具」界面入口。"""

from __future__ import annotations

import threading
import traceback

from PySide6.QtCore import QCoreApplication, Qt, QThread, Signal
from PySide6.QtGui import QIcon, QTextCursor
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    CaptionLabel,
    PrimaryPushButton,
    ProgressBar,
    PushButton,
    StrongBodyLabel,
    SubtitleLabel,
    TextEdit,
    qconfig,
)

from app.common.theme import Spacing, render_qss
from app.tools.ui_style import apply_tool_window_theme
from tasks.tools.curriculum import DEFAULT_MAX_DAY, CurriculumPlan
from tasks.tools.curriculum import run as run_flow

MAX_DAY = DEFAULT_MAX_DAY

_TOOL_CARD_QSS = """
    #descLabel, #logHeader {
        color: $text_secondary;
    }
    #statusCard {
        background-color: $surface_subtle;
        border: 1px solid $border;
        border-radius: $radius_overlay;
    }
    #dayTypeBadge {
        background-color: $fill_subtle;
        border: 1px solid $border;
        border-radius: $radius_small;
        color: $text_secondary;
        padding: 2px 8px;
    }
    #stateLabel {
        color: $text_secondary;
    }
    #statusText {
        color: $text_primary;
    }
"""


def format_plan_text(plan: CurriculumPlan) -> str:
    """将 30 天课表格式化为多行纯文本（供「查看课表」弹窗显示）。"""
    teachers = {
        "李箱": QCoreApplication.translate("CurriculumTool", "李箱"),
        "堂吉诃德": QCoreApplication.translate("CurriculumTool", "堂吉诃德"),
        "格里高尔": QCoreApplication.translate("CurriculumTool", "格里高尔"),
        "默尔索": QCoreApplication.translate("CurriculumTool", "默尔索"),
        "良秀": QCoreApplication.translate("CurriculumTool", "良秀"),
        "希斯克利夫": QCoreApplication.translate("CurriculumTool", "希斯克利夫"),
        "浮士德": QCoreApplication.translate("CurriculumTool", "浮士德"),
        "以实玛利": QCoreApplication.translate("CurriculumTool", "以实玛利"),
        "鸿璐": QCoreApplication.translate("CurriculumTool", "鸿璐"),
        "奥提斯": QCoreApplication.translate("CurriculumTool", "奥提斯"),
        "罗佳": QCoreApplication.translate("CurriculumTool", "罗佳"),
        "醉手夜客": QCoreApplication.translate("CurriculumTool", "醉手夜客"),
    }
    separator = QCoreApplication.translate("CurriculumTool", "、")
    day_line = QCoreApplication.translate("CurriculumTool", "第 {day:2d} 天：{courses}")
    lines: list[str] = []
    for day in plan.sorted_days():
        dp = plan.get(day)
        if dp is None:
            continue
        if dp.type == "exam":
            courses = QCoreApplication.translate("CurriculumTool", "战斗课程")
        else:
            courses = separator.join(teachers.get(name, name) for name in dp.courses or [])
        lines.append(day_line.format(day=day, courses=courses))
    return "\n".join(lines)


class CurriculumPlanDialog(QDialog):
    """内置 30 天课表查看弹窗（具名子类用于 QSS 类型选择器匹配）。"""


class _FlowWorker(QThread):
    status = Signal(str)
    day_changed = Signal(int, int, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        if self._stop.is_set():
            return
        from module.config import cfg
        from module.game_and_screen import screen
        from tasks.base.script_task_scheme import init_game

        should_reset_window = False
        try:
            init_game()
            should_reset_window = bool(cfg.set_windows and cfg.set_reduce_miscontact and not cfg.simulator)
            if self._stop.is_set():
                return
            results = run_flow(
                max_day=MAX_DAY,
                on_action=self.status.emit,
                on_day=self.day_changed.emit,
                should_stop=self._stop.is_set,
            )
            done = sum(1 for _, _, ok in results if ok)
            self.status.emit(
                QCoreApplication.translate("CurriculumTool", "—— 结束：处理 {total} 天，成功 {done} ——").format(
                    total=len(results), done=done
                )
            )
        except Exception:
            self.status.emit(traceback.format_exc())
        finally:
            if should_reset_window:
                screen.reset_win(activate=False)


class CurriculumTool(QWidget):
    def __init__(self):
        super().__init__()
        self.worker: _FlowWorker | None = None
        self.can_start = None
        self._plan_dialog: QDialog | None = None
        self._last_log_text: str | None = None
        self._last_log_count: int = 0
        self._stop_requested: bool = False

        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle(self.tr("切磋啄春特训"))
        self.setWindowIcon(QIcon("./assets/logo/my_icon_256X256.ico"))

        self.desc = BodyLabel(
            self.tr(
                "支持中文和英文客户端，按内置的 30 天固定全成就课表自动选课和考试。\n"
                "建议在【养成】界面第 1 天开始运行；支持中途继续，"
                "但需确保此前已选课表与内置课表一致（可点击「查看课表」核对）。"
            )
        )
        self.desc.setObjectName("descLabel")
        self.desc.setWordWrap(True)

        # 当前天数与运行状态卡片
        self.status_card = QFrame()
        self.status_card.setObjectName("statusCard")
        self.day_label = SubtitleLabel(self.tr("第 -- / {total} 天").format(total=MAX_DAY))
        self.day_type_badge = CaptionLabel(self.tr("等待识别"))
        self.day_type_badge.setObjectName("dayTypeBadge")
        self.state_label = StrongBodyLabel(self.tr("就绪"))
        self.state_label.setObjectName("stateLabel")

        day_row = QHBoxLayout()
        day_row.setSpacing(Spacing.S)
        day_row.addWidget(self.day_label)
        day_row.addWidget(self.day_type_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        day_row.addStretch(1)
        day_row.addWidget(self.state_label, 0, Qt.AlignmentFlag.AlignVCenter)

        self.progress_bar = ProgressBar()
        self.progress_bar.setRange(0, MAX_DAY)
        self.progress_bar.setValue(0)

        self.status = BodyLabel(self.tr("当前操作：就绪"))
        self.status.setObjectName("statusText")
        self.status.setWordWrap(True)

        card_layout = QVBoxLayout(self.status_card)
        card_layout.setContentsMargins(Spacing.L, Spacing.M, Spacing.L, Spacing.M)
        card_layout.setSpacing(Spacing.S)
        card_layout.addLayout(day_row)
        card_layout.addWidget(self.progress_bar)
        card_layout.addWidget(self.status)

        # 操作栏
        self.run_button = PrimaryPushButton(self.tr("开始"))
        self.run_button.clicked.connect(self.toggle_run)
        self.stop_button = PushButton(self.tr("停止/取消"))
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(self.stop_run)
        self.plan_button = PushButton(self.tr("查看课表"))
        self.plan_button.clicked.connect(self.show_plan_dialog)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(Spacing.S)
        btn_row.addWidget(self.run_button)
        btn_row.addWidget(self.stop_button)
        btn_row.addStretch(1)
        btn_row.addWidget(self.plan_button)

        # 运行日志区域
        self.log_header = CaptionLabel(self.tr("运行日志"))
        self.log_header.setObjectName("logHeader")
        self.log = TextEdit()
        self.log.setReadOnly(True)
        self.log.document().setMaximumBlockCount(3000)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(Spacing.XL, Spacing.L, Spacing.XL, Spacing.L)
        layout.setSpacing(Spacing.M)
        layout.addWidget(self.desc)
        layout.addWidget(self.status_card)
        layout.addLayout(btn_row)
        layout.addWidget(self.log_header)
        layout.addWidget(self.log, 1)

        self.resize(560, 520)
        self.setMinimumSize(460, 420)
        self._apply_theme_style()
        qconfig.themeChanged.connect(self._apply_theme_style)

    def _apply_theme_style(self) -> None:
        apply_tool_window_theme(self, "CurriculumTool")
        self.setStyleSheet(self.styleSheet() + render_qss(_TOOL_CARD_QSS))
        if self._plan_dialog is not None:
            apply_tool_window_theme(self._plan_dialog, "CurriculumPlanDialog")

    def is_running(self) -> bool:
        return self.worker is not None and self.worker.isRunning()

    def _set_current_action(self, text: str) -> None:
        self.status.setText(self.tr("当前操作：{action}").format(action=text))

    def _reset_day_display(self) -> None:
        self.day_label.setText(self.tr("第 -- / {total} 天").format(total=MAX_DAY))
        self.day_type_badge.setText(self.tr("等待识别"))
        self.progress_bar.setRange(0, MAX_DAY)
        self.progress_bar.setValue(0)

    def _on_day_changed(self, day: int, max_day: int, day_type: str) -> None:
        total = max(1, max_day)
        self.day_label.setText(self.tr("第 {day} / {total} 天").format(day=day, total=total))
        self.progress_bar.setRange(0, total)
        self.progress_bar.setValue(max(0, min(day, total)))
        if day_type == "exam":
            self.day_type_badge.setText(self.tr("战斗课程"))
            self._append(self.tr("第 {day} 天 · 战斗课程").format(day=day))
        else:
            self.day_type_badge.setText(self.tr("选课"))
            self._append(self.tr("第 {day} 天 · 开始选课").format(day=day))

    def _append(self, text: str) -> None:
        self._set_current_action(text)
        is_single_line = "\n" not in text and "\r" not in text
        doc = self.log.document()
        expected_last = (
            self._last_log_text
            if self._last_log_count == 1
            else f"{self._last_log_text} (×{self._last_log_count})"
        )
        if (
            is_single_line
            and text == self._last_log_text
            and doc.blockCount() > 0
            and doc.lastBlock().text() == expected_last
        ):
            self._last_log_count += 1
            sb = self.log.verticalScrollBar()
            prev_scroll = sb.value()
            at_bottom = prev_scroll >= sb.maximum() - 2
            cursor = QTextCursor(doc)
            cursor.movePosition(QTextCursor.MoveOperation.End)
            cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock, QTextCursor.MoveMode.KeepAnchor)
            cursor.insertText(f"{text} (×{self._last_log_count})")
            sb.setValue(sb.maximum() if at_bottom else prev_scroll)
            return

        if is_single_line:
            self._last_log_text = text
            self._last_log_count = 1
        else:
            self._last_log_text = None
            self._last_log_count = 0
        self.log.append(text)

    def _can_start(self) -> bool:
        if self.can_start is not None and not self.can_start():
            self._set_current_action(self.tr("请先停止主任务并关闭其他小工具。"))
            return False
        return True

    def toggle_run(self) -> None:
        if self.worker is not None or not self._can_start():
            return
        self.log.clear()
        self._last_log_text = None
        self._last_log_count = 0
        self._stop_requested = False
        self._reset_day_display()
        self._set_current_action(self.tr("正在初始化…"))
        self.state_label.setText(self.tr("运行中"))

        self.worker = _FlowWorker(parent=self)
        self.worker.status.connect(self._append)
        self.worker.day_changed.connect(self._on_day_changed)
        self.worker.finished.connect(self.on_finished)
        self.run_button.setText(self.tr("运行中…"))
        self.run_button.setEnabled(False)
        self.stop_button.setEnabled(True)
        self.worker.start()

    def stop_run(self) -> None:
        if self.worker is not None:
            self._stop_requested = True
            self.worker.stop()
            self.stop_button.setEnabled(False)
            self.state_label.setText(self.tr("停止中"))
            self._set_current_action(self.tr("正在停止…（等待当前步骤结束）"))

    def on_finished(self) -> None:
        if self.worker is not None:
            self.worker.deleteLater()
        self.worker = None
        self.run_button.setText(self.tr("开始"))
        self.run_button.setEnabled(True)
        self.stop_button.setEnabled(False)
        self.state_label.setText(self.tr("已停止") if self._stop_requested else self.tr("已结束"))

    def show_plan_dialog(self) -> None:
        if self._plan_dialog is not None and self._plan_dialog.isVisible():
            self._plan_dialog.raise_()
            self._plan_dialog.activateWindow()
            return
        try:
            body = format_plan_text(CurriculumPlan.load())
        except Exception as exc:
            body = self.tr("加载内置课表失败：{exc}").format(exc=exc)

        dlg = CurriculumPlanDialog(self)
        dlg.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        dlg.destroyed.connect(lambda *_: setattr(self, "_plan_dialog", None))
        dlg.setWindowTitle(self.tr("内置 30 天固定课表"))
        dlg.resize(460, 520)
        tip = BodyLabel(self.tr("以下为本工具内置的 30 天固定全成就课表，中途继续运行前请核对此前天数是否一致："))
        tip.setWordWrap(True)
        viewer = TextEdit()
        viewer.setReadOnly(True)
        viewer.setPlainText(body)
        close_btn = PushButton(self.tr("关闭"))
        close_btn.clicked.connect(dlg.close)
        bar = QHBoxLayout()
        bar.addStretch(1)
        bar.addWidget(close_btn)
        lay = QVBoxLayout(dlg)
        lay.setContentsMargins(Spacing.L, Spacing.L, Spacing.L, Spacing.L)
        lay.setSpacing(Spacing.M)
        lay.addWidget(tip)
        lay.addWidget(viewer, 1)
        lay.addLayout(bar)
        apply_tool_window_theme(dlg, "CurriculumPlanDialog")
        self._plan_dialog = dlg
        dlg.show()

    def closeEvent(self, event) -> None:
        if self.is_running():
            self._set_current_action(self.tr("正在运行，请等待结束或点停止后再关闭。"))
            event.ignore()
            return
        super().closeEvent(event)
