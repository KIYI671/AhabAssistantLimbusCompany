"""资源同步后台 Qt 信号桥。"""

from __future__ import annotations

from enum import Enum

from PySide6.QtCore import QThread, Signal

from module.resource_sync.service import (
    ResourceCheckPayload,
    ResourceCheckResult,
    ResourceSyncPlan,
    ResourceSyncService,
)


class ResourceWorkerMode(Enum):
    """声明资源同步工作线程的执行模式。"""

    CHECK_ONLY = "check_only"
    CHECK_AND_PLAN = "check_and_plan"
    APPLY_PLAN = "apply_plan"


class ResourceSyncWorker(QThread):
    """将无头 ResourceSyncService 编排桥接到 Qt 后台线程与信号。"""

    checkFinished = Signal(object)
    applyFinished = Signal(object)
    failed = Signal(str)
    progressChanged = Signal(int)

    def __init__(
        self,
        *,
        service: ResourceSyncService,
        mode: ResourceWorkerMode,
        preferred_source: str,
        check_result: ResourceCheckResult | None = None,
        sync_plan: ResourceSyncPlan | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.service = service
        self.mode = mode
        self.preferred_source = preferred_source
        self.check_result = check_result
        self.sync_plan = sync_plan
        self._last_progress: int | None = None

    def _emit_progress(self, value: int) -> None:
        normalized_value = max(0, min(100, int(value)))
        if normalized_value == self._last_progress:
            return
        self._last_progress = normalized_value
        self.progressChanged.emit(normalized_value)

    def run(self) -> None:
        try:
            if self.mode in (ResourceWorkerMode.CHECK_ONLY, ResourceWorkerMode.CHECK_AND_PLAN):
                payload = self.service.check_and_plan(
                    self.preferred_source,
                    emit_mid_progress=self.mode is ResourceWorkerMode.CHECK_AND_PLAN,
                    progress_callback=self._emit_progress,
                )
                self.checkFinished.emit(payload)
            elif self.mode is ResourceWorkerMode.APPLY_PLAN:
                if self.check_result is None or self.sync_plan is None:
                    raise ValueError("应用图片资源同步前缺少检查结果或同步计划")
                self._emit_progress(30)
                apply_result = self.service.apply_sync_plan(
                    check_result=self.check_result,
                    sync_plan=self.sync_plan,
                    progress_callback=lambda current, total: self._emit_progress(
                        self.service.map_apply_progress(current, total)
                    ),
                )
                self._emit_progress(100)
                self.applyFinished.emit(apply_result)
            else:
                raise ValueError(f"不支持的资源同步工作模式: {self.mode}")
        except Exception as exc:
            self.failed.emit(str(exc))


__all__ = ["ResourceCheckPayload", "ResourceSyncWorker", "ResourceWorkerMode"]
