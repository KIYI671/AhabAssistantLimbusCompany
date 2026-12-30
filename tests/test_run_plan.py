import pytest
from PySide6.QtTest import QTest


def mirror_task():
    from module.config import cfg

    return next(t for t in cfg.config.task_queue if t.type == "mirror")


def test_unknown_schedule_from_the_command_line_starts_nothing(farming, started) -> None:
    from module.start_command import parse_start_command

    left = farming.interface_left
    # 只留日常任务：一旦退回到按队列启动，开始前的检查不会因为缺镜牢队伍把它拦下
    left.task_panel.clear_all.click()
    next(t for t in left.task_model._tasks() if t.type == "daily").enabled = True
    left.start_tasks_from_command(parse_start_command(["AALC.exe", "start", "--exit", "autodaily99"]))

    assert started == []
    assert left.link_start_button.get_text() == "Link Start!"
    assert left.is_editable()


def test_schedule_ignores_session_only_mirror_settings_and_keeps_them(farming) -> None:
    from module.config import cfg
    from module.config.task_queue import MirrorTask
    from module.start_command import parse_start_command

    mirror = mirror_task()
    mirror.hard_mirror, mirror.no_weekly_bonuses = 1, 1
    cfg.config.autodaily_task = [False, False, False, True]

    plan = farming.interface_left.plan_from_request(parse_start_command(["AALC.exe", "start", "--exit", "autodaily"]))

    planned = plan.first(MirrorTask)
    assert (planned.hard_mirror, planned.no_weekly_bonuses) == (0, 0)
    assert (mirror.hard_mirror, mirror.no_weekly_bonuses) == (1, 1)


def test_settings_changed_after_start_do_not_reach_the_running_plan(farming, started) -> None:
    from module.config.task_queue import MirrorTask

    left = farming.interface_left
    left.task_panel.clear_all.click()
    mirror = mirror_task()
    mirror.enabled = True
    mirror.save_rewards, mirror.count = False, 3
    plan = left.manual_plan()

    mirror.save_rewards, mirror.count = True, 1

    planned = plan.first(MirrorTask)
    assert (planned.save_rewards, planned.count) == (False, 3)


@pytest.mark.parametrize("hard, label", [(True, "困难"), (False, "普通")])
def test_progress_bar_names_the_difficulty_actually_played(farming, hard, label) -> None:
    from app import mediator

    center = farming.interface_center
    center.setting_page.setCurrentWidget(center.mirror)
    mirror_task().hard_mirror = 0 if hard else 1

    mediator.mirror_signal.emit(1, 3, hard)
    QTest.qWait(50)

    assert f"（{label}）" in center.mirror.bar.text()
