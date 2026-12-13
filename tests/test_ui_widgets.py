import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QColor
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


def test_unlimited_mirror_runs_show_the_count_over_infinity() -> None:
    from app import mediator
    from app.page_card import PageMirror

    page = PageMirror()
    mediator.mirror_signal.emit(1, 3)
    mediator.mirror_signal.emit(5, 9999)

    assert page.bar.text().endswith("：5 / ∞")


def test_mirror_progress_bar_hides_when_no_runs_are_planned() -> None:
    from app import mediator
    from app.page_card import PageMirror

    page = PageMirror()
    mediator.mirror_signal.emit(1, 3)
    mediator.mirror_signal.emit(0, 0)

    assert not page.bar.isVisibleTo(page)


def test_mirror_progress_bar_spans_the_list_frame(qapp) -> None:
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
    assert [span(bar) for bar in bars] == [span(center.mirror.list_frame)]


def _farming_pages(qapp, width):
    from app.farming_interface import FarmingInterface

    farming = FarmingInterface()
    farming.resize(width, 700)
    farming.show()
    center = farming.interface_center

    def span(widget, rect=None):
        rect = rect or widget.rect()
        left = widget.mapTo(farming, rect.topLeft()).x()
        return left, left + rect.width()

    track = span(farming.interface_left)[1] + Spacing.L, span(farming.interface_right)[0] - Spacing.L
    for i in range(center.setting_page.count()):
        page = center.setting_page.widget(i)
        center.setting_page.setCurrentWidget(page)
        QTest.qWait(50)
        is_mirror = page is center.mirror
        rows = span(page.list_frame) if is_mirror else span(page.page_general, page.vbox_general.contentsRect())
        yield is_mirror, span(page), rows, span(center.pivot_stack.currentWidget()), track
    farming.close()


@pytest.mark.parametrize("width", [1032, 760])
def test_settings_pages_other_than_mirror_share_one_centred_width(qapp, width) -> None:
    pages = [(page, track) for is_mirror, page, _, _, track in _farming_pages(qapp, width) if not is_mirror]

    assert len({page for page, _ in pages}) == 1
    (left, right), (track_left, track_right) = pages[0]
    assert abs((left - track_left) - (track_right - right)) <= 1
    if width == 1032:
        assert abs((right - left) - (track_right - track_left) * 10 / 16) <= 1


@pytest.mark.parametrize("width", [1032, 760])
def test_settings_switcher_keeps_one_width_and_lines_up_with_the_rows(qapp, width) -> None:
    pages = list(_farming_pages(qapp, width))

    assert len({switcher for _, _, _, switcher, _ in pages}) == 1
    for is_mirror, _, rows, switcher, track in pages:
        for content in (rows, switcher):
            assert abs((content[0] - track[0]) - (track[1] - content[1])) <= 1
        if not is_mirror:
            assert rows == switcher


def test_tool_button_keeps_its_width_while_the_tool_runs(qapp) -> None:
    from app.tools_interface import ToolsInterface

    tools = ToolsInterface()
    tools.resize(900, 600)
    tools.show()
    qapp.processEvents()
    button = tools.get_screenshot_card.button
    idle_text, idle_width = button.text(), button.width()

    tools.get_screenshot_card.update_button(is_running=True)
    qapp.processEvents()

    assert button.text() != idle_text
    assert button.width() == idle_width
    tools.close()


def _edge_pixel(button, hovered):
    button.setAttribute(Qt.WidgetAttribute.WA_UnderMouse, hovered)
    image = button.grab().toImage()
    return image.pixelColor(1, image.height() // 2).name(QColor.NameFormat.HexArgb)


@pytest.mark.parametrize("row", ["mirror", "resonate_with_Ahab", "window_setting_button"])
def test_task_list_buttons_paint_no_background_on_hover(qapp, row) -> None:
    from app.farming_interface import FarmingInterface

    farming = FarmingInterface()
    farming.show()
    qapp.processEvents()
    widget = getattr(farming.interface_left, row).button
    button = getattr(widget, "button", widget)

    assert _edge_pixel(button, hovered=True) == _edge_pixel(button, hovered=False)
    farming.close()


def test_mirror_team_rows_line_up(qapp) -> None:
    from app.base_combination import MirrorTeamCombination

    rows = [MirrorTeamCombination(n, f"the_team_{n}", None, f"team{n}_setting") for n in (1, 10)]
    for row in rows:
        row.resize(400, 50)
        row.show()
    qapp.processEvents()

    def left_edges(row):
        return [w.mapTo(row, QPoint(0, 0)).x() for w in (row.box.check_box, row.remark_name, row.order, row.button)]

    def vertical_extent(row, widget):
        return widget.mapTo(row, QPoint(0, 0)).y(), widget.height()

    assert left_edges(rows[0]) == left_edges(rows[1])
    assert vertical_extent(rows[0], rows[0].button.button) == vertical_extent(rows[0], rows[0].remark_name)


def _tab_stops(root):
    stops, widget = [], root
    for _ in range(1000):
        widget = widget.nextInFocusChain()
        if widget is root:
            break
        if root.isAncestorOf(widget) and widget.isVisible() and widget.focusPolicy() & Qt.FocusPolicy.TabFocus:
            stops.append(widget)
    return stops


def test_tab_reaches_the_after_run_card_after_the_task_list(qapp) -> None:
    from app.farming_interface import FarmingInterface

    farming = FarmingInterface()
    farming.show()
    qapp.processEvents()
    left = farming.interface_left

    stops = _tab_stops(left)
    task_list_end = stops.index(left.clear_all.button)
    assert (
        task_list_end
        < stops.index(left.after_completion_selector.edit_button)
        < stops.index(left.link_start_button.button)
    )


def test_tab_skips_the_arrow_buttons_of_a_number_box(qapp) -> None:
    from app.page_card import PageMirror

    page = PageMirror()
    page.show()
    qapp.processEvents()

    spin_box = page.mirror_count.box.spin_box
    stops = _tab_stops(page.mirror_count)
    assert spin_box in stops
    assert not [stop for stop in stops if stop.parent() is spin_box and stop is not spin_box.lineEdit()]


def test_after_run_dialog_headings_sit_right_above_their_options(qapp) -> None:
    from app.farming_interface import AfterCompletionActionEditor, FarmingInterface

    farming = FarmingInterface()
    farming.resize(1080, 700)
    farming.show()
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


def test_date_box_warns_only_when_the_picked_date_is_too_early(qapp) -> None:
    import datetime

    from PySide6.QtCore import QDate

    from app.card.messagebox_custom import MessageBoxDate
    from app.farming_interface import FarmingInterface

    window = FarmingInterface()
    window.resize(1080, 700)
    window.show()
    box = MessageBoxDate("date", datetime.datetime(2025, 3, 4, 20, 0), window)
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
