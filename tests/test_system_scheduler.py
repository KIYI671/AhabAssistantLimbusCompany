"""
计划任务入口把合法的时间交给系统实现，非法时间在注册前拒绝。
"""

import pytest

from module.system.scheduler import ScheduleHelper


class RecordingScheduler:
    def __init__(self) -> None:
        self.calls: list[tuple[object, ...]] = []

    def register_daily_task(self, task_name: str, cmd_line: str, h: int, m: int) -> None:
        self.calls.append(("daily", task_name, cmd_line, h, m))

    def register_onstart_task(self, task_name: str, cmd_line: str) -> None:
        self.calls.append(("onstart", task_name, cmd_line))

    def unregister_task(self, task_name: str) -> None:
        self.calls.append(("unregister", task_name))


def test_daily_task_is_registered_through_the_system_scheduler() -> None:
    backend = RecordingScheduler()
    helper = ScheduleHelper(backend)

    helper.register_daily_task("AALC Daily Task", "start --exit autodaily", 23, 59)
    helper.unregister_task("AALC Daily Task")

    assert backend.calls == [
        ("daily", "AALC Daily Task", "start --exit autodaily", 23, 59),
        ("unregister", "AALC Daily Task"),
    ]


@pytest.mark.parametrize(("h", "m"), [(24, 0), (-1, 0), (8, 60)])
def test_invalid_daily_time_is_rejected_before_registration(h: int, m: int) -> None:
    backend = RecordingScheduler()

    with pytest.raises(ValueError):
        ScheduleHelper(backend).register_daily_task("AALC Daily Task", "", h, m)

    assert backend.calls == []
