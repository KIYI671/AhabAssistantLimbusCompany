from PySide6.QtCore import QCoreApplication, QEvent, QRect, QSize, Qt, Signal
from PySide6.QtGui import QFont, QPainter
from PySide6.QtWidgets import QHBoxLayout, QSizePolicy, QStyle, QStyleOptionButton, QWidget
from qfluentwidgets import (
    BodyLabel,
    CheckBox,
    IconWidget,
    LineEdit,
    ToolTipFilter,
    ToolTipPosition,
    TransparentToolButton,
    themeColor,
)
from qfluentwidgets import FluentIcon as FIF
from qfluentwidgets.common.font import getFont

from app.base_combination import TASK_ROW_BUTTON_SIZE, TASK_ROW_HEIGHT, TASK_ROW_MARGINS, fit_task_row_button
from app.base_tools import HoverRow, use_gear_icon
from app.common.icons import AppIcons, LiveColoredIcon
from app.common.theme import Radius, accent_tint, theme_palette

ACTION_ICONS = {"copy": FIF.COPY, "rename": FIF.EDIT, "delete": FIF.DELETE}
ACTION_ICON_SIZE = 16


def gear_button(parent: QWidget) -> TransparentToolButton:
    button = TransparentToolButton(AppIcons.SETTING, parent)
    button.setCheckable(True)
    button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    use_gear_icon(button)
    fit_task_row_button(button)
    return button


def checkbox_geometry(check_box: CheckBox) -> tuple[QRect, int]:
    """勾选框方框的位置，以及文字起点的 x"""
    option = QStyleOptionButton()
    check_box.initStyleOption(option)
    style = check_box.style()
    indicator = style.subElementRect(QStyle.SubElement.SE_CheckBoxIndicator, option, check_box)
    text = style.subElementRect(QStyle.SubElement.SE_CheckBoxContents, option, check_box)
    return indicator, text.left()


class ElidedLabel(BodyLabel):
    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self._full_text = ""
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    @property
    def full_text(self) -> str:
        return self._full_text

    def set_full_text(self, text: str) -> None:
        self._full_text = text
        self._elide()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._elide()

    def _elide(self) -> None:
        self.setText(self.fontMetrics().elidedText(self._full_text, Qt.TextElideMode.ElideRight, self.width()))


class TaskRow(HoverRow):
    """任务列表的一行。行上的空白和标题不接鼠标按下，交给 ListView 处理选中、拖动排序和双击改名"""

    checkToggled = Signal(str, bool)
    actionTriggered = Signal(str, str)
    gearClicked = Signal(str)
    renamed = Signal(str, str)

    def __init__(self, task_id: str, action_tooltips: dict[str, str], parent: QWidget | None = None):
        super().__init__(parent)
        self.task_id = task_id
        self._running = False
        self._selected = False
        self._editable = True
        self.setFixedHeight(TASK_ROW_HEIGHT)

        layout = QHBoxLayout(self)
        layout.setContentsMargins(*TASK_ROW_MARGINS)
        layout.setSpacing(0)

        self.check_box = CheckBox(self)
        self.check_box.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        indicator, text_left = checkbox_geometry(self.check_box)
        self.check_box.setFixedWidth(indicator.right() + 1)
        self.check_box.clicked.connect(lambda checked: self.checkToggled.emit(self.task_id, checked))
        layout.addWidget(self.check_box)
        layout.addSpacing(text_left - indicator.right() - 1)

        self.title = ElidedLabel(self)
        layout.addWidget(self.title, 1)
        # 改名框只能放在行里：setIndexWidget 占用了 ListView 给这一格放编辑框的位置，edit() 不会再建编辑框
        self.name_edit = LineEdit(self)
        self.name_edit.setFixedHeight(TASK_ROW_BUTTON_SIZE)
        self.name_edit.hide()
        self.name_edit.editingFinished.connect(self._commit_rename)
        self.name_edit.installEventFilter(self)
        layout.addWidget(self.name_edit, 1)

        self.action_buttons: dict[str, TransparentToolButton] = {}
        for name, icon in ACTION_ICONS.items():
            button = TransparentToolButton(self)
            # 整行悬停时已经有浅底，行内按钮不画底，只在鼠标移上去时把图标换成强调色
            button.setIcon(
                LiveColoredIcon(
                    icon, lambda b=button: themeColor() if b.underMouse() else theme_palette().icon_secondary
                )
            )
            button.setIconSize(QSize(ACTION_ICON_SIZE, ACTION_ICON_SIZE))
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            fit_task_row_button(button)
            button.installEventFilter(ToolTipFilter(button, showDelay=300, position=ToolTipPosition.TOP))
            button.clicked.connect(lambda _=False, n=name: self.actionTriggered.emit(n, self.task_id))
            button.hide()
            layout.addWidget(button)
            self.action_buttons[name] = button
        self.set_tooltips(action_tooltips)

        self.gear = gear_button(self)
        self.gear.clicked.connect(lambda: self.gearClicked.emit(self.task_id))
        layout.addWidget(self.gear)

    def set_tooltips(self, tooltips: dict[str, str]) -> None:
        for name, button in self.action_buttons.items():
            button.setToolTip(tooltips.get(name, ""))

    def set_state(self, *, title: str, checked: bool, running: bool) -> None:
        if running != self._running:
            self._running = running
            self.title.setFont(getFont(14, QFont.Weight.DemiBold if running else QFont.Weight.Normal))
            self.update()
        self.title.set_full_text(title)
        self.check_box.setChecked(checked)

    def is_renaming(self) -> bool:
        return not self.name_edit.isHidden()

    def begin_rename(self) -> None:
        self.name_edit.setText(self.title.full_text)
        self.title.hide()
        self.name_edit.show()
        self._sync_actions()
        self.name_edit.setFocus()
        self.name_edit.selectAll()

    def cancel_rename(self) -> None:
        # 先换回标题再让改名框失焦，失焦触发的 editingFinished 看到它已隐藏就不会提交
        self.name_edit.hide()
        self.title.show()
        self._sync_actions()

    def _commit_rename(self) -> None:
        if not self.is_renaming():
            return
        text = self.name_edit.text()
        self.cancel_rename()
        self.renamed.emit(self.task_id, text)

    def eventFilter(self, watched, event):
        if watched is self.name_edit and event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            self.cancel_rename()
            return True
        return super().eventFilter(watched, event)

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        self.gear.setChecked(selected)
        self._sync_actions()

    def set_editable(self, editable: bool) -> None:
        self._editable = editable
        self.check_box.setEnabled(editable)
        self._sync_actions()

    def _sync_actions(self) -> None:
        # 改名时把按钮收起，改名框才有整行的宽度
        show = self._editable and (self._selected or self.underMouse()) and not self.is_renaming()
        for button in self.action_buttons.values():
            button.setVisible(show)

    def enterEvent(self, e):
        super().enterEvent(e)
        self._sync_actions()

    def leaveEvent(self, e):
        super().leaveEvent(e)
        self._sync_actions()

    def paintEvent(self, e):
        if not self._running:
            super().paintEvent(e)
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(accent_tint())
        painter.drawRoundedRect(self.rect(), Radius.CONTROL, Radius.CONTROL)


class WindowSettingsRow(HoverRow):
    """窗口设置不是可勾选的任务：图标放在勾选框的位置、和方框一样大，文字和下面各任务的标题对齐"""

    clicked = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedHeight(TASK_ROW_HEIGHT)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(*TASK_ROW_MARGINS)
        layout.setSpacing(0)

        probe = CheckBox()
        indicator, text_left = checkbox_geometry(probe)
        probe.deleteLater()
        icon = IconWidget(FIF.APPLICATION, self)
        icon.setFixedSize(indicator.size())
        layout.addSpacing(indicator.left())
        layout.addWidget(icon)
        layout.addSpacing(text_left - indicator.right() - 1)
        self.label = BodyLabel(self)
        layout.addWidget(self.label, 1)
        self.gear = gear_button(self)
        self.gear.clicked.connect(self.clicked)
        layout.addWidget(self.gear)

    def set_selected(self, selected: bool) -> None:
        self.gear.setChecked(selected)

    def retranslateUi(self) -> None:
        self.label.setText(QCoreApplication.translate("TaskQueue", "窗口设置"))

    def mousePressEvent(self, e):
        if e.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit()
        super().mousePressEvent(e)
