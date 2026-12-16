import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import datetime

import pytest
from PySide6.QtCore import QDate, QPoint, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from app.common.theme import Spacing


@pytest.fixture(scope="module", autouse=True)
def qapp():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def farming(qapp):
    from app.farming_interface import FarmingInterface

    window = FarmingInterface()
    window.resize(1080, 700)
    window.show()
    qapp.processEvents()
    yield window
    window.close()


@pytest.fixture
def settings_page(qapp):
    from app.setting_interface import SettingInterface

    page = SettingInterface()
    page.resize(1080, 700)
    page.show()
    qapp.processEvents()
    yield page
    page.close()


def tab_stops(root):
    stops, widget = [], root
    for _ in range(1000):
        widget = widget.nextInFocusChain()
        if widget is root:
            break
        if root.isAncestorOf(widget) and widget.isVisible() and widget.focusPolicy() & Qt.FocusPolicy.TabFocus:
            stops.append(widget)
    return stops


def test_mirror_run_shows_its_progress_under_the_team_list(qapp, farming) -> None:
    from app import mediator

    center = farming.interface_center
    center.setting_page.setCurrentWidget(center.mirror)
    page = center.mirror

    mediator.mirror_signal.emit(1, 3, False)
    QTest.qWait(50)
    assert page.bar.isVisible()
    assert (page.bar.value(), page.bar.maximum()) == (1, 3)
    assert page.bar.mapTo(page, QPoint(0, 0)).x() == page.list_frame.mapTo(page, QPoint(0, 0)).x()
    assert page.bar.width() == page.list_frame.width()

    mediator.mirror_signal.emit(5, 9999, False)
    assert page.bar.text().endswith("：5 / ∞")

    mediator.mirror_signal.emit(0, 0, False)
    assert not page.bar.isVisible()


@pytest.mark.parametrize("width", [1032, 760])
def test_switching_settings_pages_keeps_the_switcher_and_pages_in_place(qapp, farming, width) -> None:
    farming.resize(width, 700)
    center = farming.interface_center

    def span(widget, rect=None):
        rect = rect or widget.rect()
        left = widget.mapTo(farming, rect.topLeft()).x()
        return left, left + rect.width()

    track = span(farming.interface_left)[1] + Spacing.L, span(farming.interface_right)[0] - Spacing.L
    switchers, page_spans = set(), set()
    for i in range(center.setting_page.count()):
        page = center.setting_page.widget(i)
        center.setting_page.setCurrentWidget(page)
        QTest.qWait(50)
        switcher = span(center.pivot_stack.currentWidget())
        if page is center.mirror:
            rows = span(page.list_frame)
        else:
            rows = span(page.page_general, page.vbox_general.contentsRect())
            assert rows == switcher
            page_spans.add(span(page))
        for left, right in (switcher, rows):
            assert abs((left - track[0]) - (track[1] - right)) <= 1
        switchers.add(switcher)

    assert len(switchers) == 1
    assert len(page_spans) == 1
    if width == 1032:
        left, right = page_spans.pop()
        assert abs((right - left) - (track[1] - track[0]) * 10 / 16) <= 1


def test_running_a_tool_keeps_its_button_width(qapp) -> None:
    from app.tools_interface import ToolsInterface

    tools = ToolsInterface()
    tools.resize(900, 600)
    tools.show()
    qapp.processEvents()
    card = tools.get_screenshot_card
    idle_text, idle_width = card.button.text(), card.button.width()

    card.update_button(is_running=True)
    qapp.processEvents()

    assert card.button.text() != idle_text
    assert card.button.width() == idle_width
    tools.close()


def test_mirror_team_rows_line_up_from_team_1_to_team_10(qapp) -> None:
    from app.base_combination import MirrorTeamCombination

    rows = [MirrorTeamCombination(n, f"the_team_{n}", None, f"team{n}_setting") for n in (1, 10)]
    for row in rows:
        row.resize(400, 50)
        row.show()
    qapp.processEvents()

    def left_edges(row):
        return [w.mapTo(row, QPoint(0, 0)).x() for w in (row.box.check_box, row.remark_name, row.order, row.button)]

    assert left_edges(rows[0]) == left_edges(rows[1])
    button, remark = rows[0].button.button, rows[0].remark_name
    assert (button.mapTo(rows[0], QPoint(0, 0)).y(), button.height()) == (
        remark.mapTo(rows[0], QPoint(0, 0)).y(),
        remark.height(),
    )


def test_after_run_dialog_headings_sit_right_above_their_options(qapp, farming) -> None:
    from app.farming_interface import AfterCompletionActionEditor

    farming.interface_left.after_completion_selector.edit_button.click()
    qapp.processEvents()
    editor = farming.window().findChild(AfterCompletionActionEditor)

    def gap(upper, lower):
        return lower.geometry().top() - upper.geometry().bottom() - 1

    for heading, first_option in (
        (editor.label_actions, editor.box_exit_game),
        (editor.label_power, editor.power_combo),
    ):
        assert heading.height() == heading.sizeHint().height()
        assert gap(heading, first_option) == Spacing.S
    assert gap(editor.box_exit_aalc, editor.label_power) > Spacing.S


def test_tab_goes_from_the_task_list_to_the_after_run_card_then_link_start(farming) -> None:
    left = farming.interface_left
    stops = tab_stops(left)

    assert (
        stops.index(left.task_panel.clear_all)
        < stops.index(left.after_completion_selector.edit_button)
        < stops.index(left.link_start_button.button)
    )


def test_tab_skips_the_arrow_buttons_of_a_number_box(qapp) -> None:
    from app.page_card import PageMirror

    page = PageMirror()
    page.show()
    qapp.processEvents()
    spin_box = page.mirror_count.box.spin_box

    stops = tab_stops(page.mirror_count)

    assert spin_box in stops
    assert not [stop for stop in stops if stop.parent() is spin_box and stop is not spin_box.lineEdit()]


def test_picking_a_date_too_early_warns_and_saves_the_earliest_date(qapp, farming) -> None:
    from app.card.messagebox_custom import MessageBoxDate

    box = MessageBoxDate("date", datetime.datetime(2025, 3, 4, 20, 0), farming)
    box.show()
    qapp.processEvents()
    assert not box.earliest_hint.isVisible()

    box.datePicker.setDate(QDate(2024, 1, 1))
    assert box.earliest_hint.isVisible()
    assert box.getDateTime() == datetime.datetime(2024, 5, 18)

    box.datePicker.setDate(QDate(2024, 6, 1))
    assert not box.earliest_hint.isVisible()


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
