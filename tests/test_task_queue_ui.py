from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication


def click(widget) -> None:
    QTest.mouseClick(widget, Qt.MouseButton.LeftButton)
    QApplication.processEvents()


def row_of(view, task_type: str):
    model = view.task_model
    return next(view.row_widget(r) for r in range(model.rowCount()) if model.task_at(r).type == task_type)


def test_while_running_other_tasks_can_be_viewed_but_not_changed(farming) -> None:
    from app import mediator
    from module.config import cfg

    left, center = farming.interface_left, farming.interface_center
    panel = left.task_panel
    view = panel.queue_view
    click(panel.clear_all)
    click(row_of(view, "daily").check_box)
    reward = next(t for t in cfg.config.task_queue if t.type == "reward")
    mail_before = reward.mail

    left.start_and_stop_tasks()
    assert not left.is_editable()

    click(row_of(view, "reward").gear)
    assert center.setting_page.currentWidget() is center.get_reward
    click(center.get_reward.claim_mail_rewards.check_box)
    assert reward.mail == mail_before
    assert center.get_reward.claim_mail_rewards.check_box.isChecked() == mail_before

    click(panel.window_row.gear)
    assert center.setting_page.currentWidget() is center.set_windows

    mediator.script_finished.emit()
    QApplication.processEvents()
    assert left.is_editable()
    click(row_of(view, "reward").gear)
    click(center.get_reward.claim_mail_rewards.check_box)
    assert reward.mail == (not mail_before)


def test_session_only_hard_mirror_stays_out_of_config_yaml(farming) -> None:
    from ruamel.yaml import YAML

    from module.config import cfg

    center = farming.interface_center
    view = farming.interface_left.task_panel.queue_view
    mirror = next(t for t in cfg.config.task_queue if t.type == "mirror")
    click(row_of(view, "mirror").gear)
    center.mirror.pivot.items["advanced"].click()
    QApplication.processEvents()

    def on_disk() -> int:
        cfg.save(instant=True)
        saved = YAML().load(cfg.config_path.read_text(encoding="utf-8"))
        return next(t for t in saved["task_queue"] if t["id"] == mirror.id)["hard_mirror"]

    click(center.mirror.hard_mirror.check_box)
    assert mirror.hard_mirror == 1
    assert on_disk() == 0

    click(center.mirror.hard_mirror.check_box)
    QTest.mouseClick(center.mirror.hard_mirror.check_box, Qt.MouseButton.RightButton)
    QApplication.processEvents()
    assert mirror.hard_mirror == 2
    assert on_disk() == 2
