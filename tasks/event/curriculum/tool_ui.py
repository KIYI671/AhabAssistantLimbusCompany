"""切磋啄春特训：AALC「小工具」界面入口。"""

from __future__ import annotations

import threading
import traceback

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from tasks.tools.ui_style import apply_tool_window_theme

from .config import CurriculumPlan
from .engine import run as run_flow
from .window import WindowAligner

MAX_DAY = 30


def format_plan_text(plan: CurriculumPlan) -> str:
    """将 30 天课表格式化为多行纯文本（供「查看课表」弹窗显示）。"""
    lines: list[str] = []
    for day in plan.sorted_days():
        dp = plan.get(day)
        if dp is None:
            continue
        if dp.type == "exam":
            lines.append(f"第 {day:2d} 天：战斗课程")
            continue
        lines.append(f"第 {day:2d} 天：{'、'.join(dp.courses or [])}")
    return "\n".join(lines)


class _FlowWorker(QThread):
    status = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._stop = threading.Event()

    def stop(self) -> None:
        self._stop.set()

    def run(self) -> None:
        if self._stop.is_set():
            return
        aligner = WindowAligner(should_stop=self._stop.is_set)
        try:
            aligner.apply()
            if self._stop.is_set():
                return
            results = run_flow(
                max_day=MAX_DAY,
                on_action=self.status.emit,
                should_stop=self._stop.is_set,
            )
            done = sum(1 for _, _, ok in results if ok)
            self.status.emit(f"—— 结束：处理 {len(results)} 天，成功 {done} ——")
        except Exception:
            self.status.emit(traceback.format_exc())
        finally:
            aligner.restore()


class CurriculumTool(QWidget):
    def __init__(self):
        super().__init__()
        self.worker: _FlowWorker | None = None
        self.can_start = None
        self._plan_dialog: QDialog | None = None
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle(self.tr("切磋啄春特训"))

        self.desc = QLabel(
            self.tr(
                "自动特训：惜春自己在学习（全自动选课考试）获得全成就，仅支持零协会汉化。\n"
                "内置 30 天固定课表，建议在【养成】界面第 1 天开始运行；支持中途继续，"
                "但需确保此前已选课表与内置课表一致（可点击「查看课表」核对）。"
            )
        )
        self.desc.setWordWrap(True)

        self.run_button = QPushButton(self.tr("开始"))
        self.run_button.clicked.connect(self.toggle_run)
        self.stop_button = QPushButton(self.tr("停止/取消"))
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(self.stop_run)
        self.plan_button = QPushButton(self.tr("查看课表"))
        self.plan_button.clicked.connect(self.show_plan_dialog)

        btn_row = QHBoxLayout()
        btn_row.addWidget(self.run_button)
        btn_row.addWidget(self.stop_button)
        btn_row.addStretch(1)
        btn_row.addWidget(self.plan_button)

        self.status = QLabel(self.tr("就绪"))
        self.status.setWordWrap(True)
        self.log = QTextEdit()
        self.log.setReadOnly(True)

        layout = QVBoxLayout(self)
        layout.addWidget(self.desc)
        layout.addLayout(btn_row)
        layout.addWidget(self.status)
        layout.addWidget(self.log)
        self.resize(600, 480)
        apply_tool_window_theme(self, "CurriculumTool")

    def is_running(self) -> bool:
        return self.worker is not None and self.worker.isRunning()

    def _append(self, text: str) -> None:
        self.log.append(text)
        self.status.setText(text)

    def _can_start(self) -> bool:
        if self.can_start is not None and not self.can_start():
            self.status.setText(self.tr("请先停止主任务并关闭其他小工具。"))
            return False
        return True

    def toggle_run(self) -> None:
        if self.worker is not None or not self._can_start():
            return
        self.log.clear()
        self.worker = _FlowWorker(parent=self)
        self.worker.status.connect(self._append)
        self.worker.finished.connect(self.on_finished)
        self.run_button.setText(self.tr("运行中…"))
        self.run_button.setEnabled(False)
        self.stop_button.setEnabled(True)
        self.worker.start()

    def stop_run(self) -> None:
        if self.worker is not None:
            self.worker.stop()
            self.stop_button.setEnabled(False)
            self.status.setText(self.tr("正在停止…（等待当前步骤结束）"))

    def on_finished(self) -> None:
        if self.worker is not None:
            self.worker.deleteLater()
        self.worker = None
        self.run_button.setText(self.tr("开始"))
        self.run_button.setEnabled(True)
        self.stop_button.setEnabled(False)

    def show_plan_dialog(self) -> None:
        if self._plan_dialog is not None and self._plan_dialog.isVisible():
            self._plan_dialog.raise_()
            self._plan_dialog.activateWindow()
            return
        try:
            body = format_plan_text(CurriculumPlan.load())
        except Exception as exc:
            body = f"加载内置课表失败：{exc}"

        dlg = QDialog(self)
        dlg.setWindowTitle(self.tr("内置 30 天固定课表"))
        dlg.resize(460, 520)
        tip = QLabel(self.tr("以下为本工具内置的 30 天固定全成就课表，中途继续运行前请核对此前天数是否一致："))
        tip.setWordWrap(True)
        viewer = QTextEdit()
        viewer.setReadOnly(True)
        viewer.setPlainText(body)
        close_btn = QPushButton(self.tr("关闭"))
        close_btn.clicked.connect(dlg.close)
        bar = QHBoxLayout()
        bar.addStretch(1)
        bar.addWidget(close_btn)
        lay = QVBoxLayout(dlg)
        lay.addWidget(tip)
        lay.addWidget(viewer)
        lay.addLayout(bar)
        apply_tool_window_theme(dlg, "CurriculumPlanDialog")
        self._plan_dialog = dlg
        dlg.show()

    def closeEvent(self, event) -> None:
        if self.is_running():
            self.status.setText(self.tr("正在运行，请等待结束或点停止后再关闭。"))
            event.ignore()
            return
        super().closeEvent(event)
