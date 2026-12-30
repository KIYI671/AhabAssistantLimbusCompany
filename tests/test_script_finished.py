from PySide6.QtCore import QObject, QThread, Signal
from PySide6.QtTest import QSignalSpy

from app import farming_interface as farming


class Worker(QThread):
    def run(self):
        self.exec()

    def terminate(self):
        # Exit cooperatively so the test controls when finished is delivered.
        self.quit()


class Panel(QObject):
    create_and_start_script = farming.FarmingInterfaceLeft.create_and_start_script
    stop_script = farming.FarmingInterfaceLeft.stop_script
    _handle_script_thread_finished = farming.FarmingInterfaceLeft._handle_script_thread_finished


class Events(QObject):
    script_finished = Signal()
    script_stopped = Signal()


def test_delayed_finish_after_restart(monkeypatch, qapp):

    events = Events()
    monkeypatch.setattr(farming, "mediator", events)
    monkeypatch.setattr(farming, "my_script_task", Worker)
    monkeypatch.setattr(farming.ui_log_dispatcher, "clear", lambda: None)
    finished = QSignalSpy(events.script_finished)
    stopped = QSignalSpy(events.script_stopped)
    panel = Panel()
    panel.create_and_start_script()
    old = panel.my_script
    panel.stop_script()
    assert old.wait(3000)
    panel.create_and_start_script()
    current = panel.my_script
    try:
        qapp.processEvents()
        assert finished.count() == 0
        assert stopped.count() == 1
        assert panel.my_script is current and current.isRunning()
    finally:
        current.quit()
        assert current.wait(3000)
    qapp.processEvents()
    assert finished.count() == 1
    assert panel.my_script is None

    # The worker has exited, but its queued signal has not been handled yet.
    panel.create_and_start_script()
    pending = panel.my_script
    pending.quit()
    assert pending.wait(3000)
    panel.stop_script()
    qapp.processEvents()
    assert finished.count() == 1
    assert stopped.count() == 2
    assert panel.my_script is None
