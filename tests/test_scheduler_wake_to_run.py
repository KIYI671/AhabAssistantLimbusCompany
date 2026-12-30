from types import SimpleNamespace

from module.system.scheduler import WindowsTaskScheduler


def test_register_daily_task_enables_wake_to_run():
    created_trigger = SimpleNamespace(StartBoundary=None, DaysInterval=None, Enabled=False)
    task_def = SimpleNamespace(
        Settings=SimpleNamespace(WakeToRun=False),
        Triggers=SimpleNamespace(Create=lambda _trigger_type: created_trigger),
    )
    registered = []

    scheduler = WindowsTaskScheduler.__new__(WindowsTaskScheduler)
    scheduler._new_task_definition = lambda _name, _cmd, _desc: task_def
    scheduler._register = lambda name, td: registered.append((name, td))

    scheduler.register_daily_task("AALC Daily", "start --exit autodaily", 6, 0)

    assert task_def.Settings.WakeToRun is True
    assert registered == [("AALC Daily", task_def)]
