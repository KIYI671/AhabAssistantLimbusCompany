import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint
from PySide6.QtWidgets import QApplication



@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


def test_mirror_progress_bar_spans_the_settings_switcher(qapp) -> None:
    from app import mediator
    from app.base_combination import TextProgressBar
    from app.farming_interface import FarmingInterface

    farming = FarmingInterface()
    center = farming.interface_center
    center.setting_page.setCurrentWidget(center.mirror)
    farming.resize(1200, 700)
    farming.show()
    mediator.mirror_signal.emit(1, 3)
    qapp.processEvents()

    def span(widget):
        return widget.mapTo(center, QPoint(0, 0)).x(), widget.width()

    bars = [bar for bar in center.mirror.findChildren(TextProgressBar) if bar.isVisible()]
    assert [span(bar) for bar in bars] == [span(center.mirror.pivot)]
