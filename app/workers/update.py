from __future__ import annotations

from threading import Thread
from typing import Callable

from PySide6.QtCore import QT_TRANSLATE_NOOP, Qt, QThread, Signal
from qfluentwidgets import InfoBarPosition

from app import mediator
from app.card.messagebox_custom import BaseInfoBar
from module.config import cfg
from module.decorator.decorator import begin_and_finish_time_log
from module.update.check_update import (
    DEFAULT_REPO_NAME,
    DEFAULT_REPO_OWNER,
    UpdateCheckResult,
    UpdateStatus,
    check_latest_update,
    resolve_assets_download_url,
    update,
)


class UpdateThread(QThread):
    """更新检查后台 Qt 信号桥。"""

    updateSignal = Signal(UpdateStatus)

    def __init__(self, timeout, flag):
        super().__init__()
        self.timeout = timeout
        self.flag = flag
        self.user = DEFAULT_REPO_OWNER
        self.repo = DEFAULT_REPO_NAME
        self.result = UpdateCheckResult(status=UpdateStatus.FAILURE)
        self.error_msg = ""
        self.title = ""
        self.content = ""

    @property
    def new_version(self) -> str:
        return self.result.new_version

    @property
    def is_current_version_latest(self) -> bool:
        return self.result.is_current_version_latest

    @property
    def is_prerelease(self) -> bool:
        return self.result.is_prerelease

    @property
    def github_assets_url(self) -> str | None:
        return self.result.github_assets_url

    def run(self) -> None:
        result = check_latest_update(flag=self.flag, user=self.user, repo=self.repo)
        if result.skipped:
            return
        self.result = result
        if result.error_msg:
            self.error_msg = result.error_msg
        if result.status is UpdateStatus.UPDATE_AVAILABLE:
            self.title = self.tr("发现新版本：{Old_version} ——> {New_version}\n更新日志:").format(
                Old_version=cfg.version, New_version=result.new_version
            )
            self.content = result.release_note_html
        self.updateSignal.emit(result.status)

    def get_assets_url(self) -> str | None:
        download = resolve_assets_download_url(
            self.github_assets_url,
            user=self.user,
            repo=self.repo,
        )
        if download.error_code is not None:
            self.code = download.error_code
        if download.error_msg:
            self.error_msg = download.error_msg
        if download.failed:
            self.updateSignal.emit(UpdateStatus.FAILURE)
            return None
        return download.url


def handle_update_status(
    self,
    update_thread: UpdateThread,
    status: UpdateStatus,
    *,
    show_success: bool = True,
    show_failure: bool = True,
    show_update_dialog: bool = True,
):
    """根据更新状态执行默认的界面提示逻辑。"""
    if status == UpdateStatus.UPDATE_AVAILABLE:
        if show_update_dialog:
            self.window().download_update(update_thread)
    elif status == UpdateStatus.SUCCESS:
        if not show_success:
            return

        BaseInfoBar.success(
            title=QT_TRANSLATE_NOOP("BaseInfoBar", "当前是最新版本(＾∀＾●)"),
            content="",
            orient=Qt.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP,
            duration=1000,
            parent=self,
        )
    else:
        if not show_failure:
            return

        BaseInfoBar.warning(
            title=QT_TRANSLATE_NOOP("BaseInfoBar", "检测更新失败(╥﹏╥)"),
            content=update_thread.error_msg,
            orient=Qt.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP,
            duration=5000,
            parent=self,
        )


@begin_and_finish_time_log(task_name="检查更新")
def check_update(
    self,
    timeout=5,
    flag=False,
    on_finished: Callable[[UpdateStatus, UpdateThread], None] | None = None,
    *,
    show_success: bool = True,
    show_failure: bool = True,
    show_update_dialog: bool = True,
):
    """启动更新检查线程，并允许调用方监听完成结果。"""
    update_thread = UpdateThread(timeout, flag)

    def handler_update(status):
        handle_update_status(
            self,
            update_thread,
            status,
            show_success=show_success,
            show_failure=show_failure,
            show_update_dialog=show_update_dialog,
        )
        if on_finished is not None:
            on_finished(status, update_thread)

    self.update_thread = update_thread
    update_thread.updateSignal.connect(handler_update)
    update_thread.start()


def start_update_thread(update_thread: UpdateThread) -> Thread:
    """在后台解析下载地址并下载更新包，退出时不等待网络请求。"""

    def download():
        try:
            assets_url = update_thread.get_assets_url()
            if assets_url:
                update(
                    assets_url,
                    version=getattr(update_thread, "new_version", ""),
                    release_note_html=getattr(update_thread, "content", ""),
                    on_progress=mediator.update_progress.emit,
                    on_download_complete=mediator.download_complete.emit,
                )
        finally:
            # 地址解析失败也要恢复下载状态，统一在这里发送一次结束信号。
            mediator.download_finished.emit()

    thread = Thread(target=download, daemon=True)
    thread.start()
    return thread
