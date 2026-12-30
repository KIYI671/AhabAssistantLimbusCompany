"""无头任务层与外部界面/通知桥接的回调定义。"""

from __future__ import annotations

from dataclasses import dataclass
from threading import Event
from typing import Callable


@dataclass(frozen=True, slots=True)
class TaskHooks:
    """无头任务执行期间的可选外部通知回调集合。"""

    on_hdr_warning: Callable[[Event], None] | None = None
    on_mirror_progress: Callable[[int, int, bool], None] | None = None
    on_mirror_finished: Callable[[], None] | None = None
    on_task_started: Callable[[str], None] | None = None
    on_task_completed: Callable[[str], None] | None = None
    on_enkephalin_stall: Callable[[str], None] | None = None


_default_task_hooks = TaskHooks()


def get_task_hooks() -> TaskHooks:
    return _default_task_hooks


def set_task_hooks(hooks: TaskHooks | None) -> None:
    global _default_task_hooks
    _default_task_hooks = hooks if hooks is not None else TaskHooks()
