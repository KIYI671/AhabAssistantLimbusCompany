import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app.common.theme import Spacing


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def settings_page():
    from app.setting_interface import SettingInterface

    page = SettingInterface()
    page.resize(1080, 700)
    page.show()
    QApplication.processEvents()
    yield page
    page.close()


def test_mirror_task_progress_shows_a_progress_bar() -> None:
    from app import mediator
    from app.base_combination import TextProgressBar
    from app.page_card import PageMirror

    page = PageMirror()
    mediator.mirror_signal.emit(1, 3)

    bars = [bar for bar in page.findChildren(TextProgressBar) if bar.isVisibleTo(page)]
    assert [(bar.value(), bar.maximum()) for bar in bars] == [(1, 3)]


def test_arrow_keys_in_the_settings_nav_scroll_to_the_chosen_group(settings_page) -> None:
    nav = settings_page.setting_nav
    QTest.keyClick(nav.nav_list, Qt.Key.Key_Down)
    QTest.keyClick(nav.nav_list, Qt.Key.Key_Down)

    group = nav.nav_items[2][2]
    assert group.mapTo(settings_page.content_scroll.viewport(), QPoint(0, 0)).y() == Spacing.S


def test_end_key_keeps_the_last_settings_group_highlighted(settings_page) -> None:
    nav = settings_page.setting_nav.nav_list
    QTest.keyClick(nav, Qt.Key.Key_End)

    bar = settings_page.content_scroll.verticalScrollBar()
    assert bar.value() == bar.maximum(), "最后一组到不了顶部，页面应停在最底下"
    assert nav.currentRow() == nav.count() - 1
