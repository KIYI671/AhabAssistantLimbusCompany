from typing import Any, Callable, Union

from PySide6.QtCore import QEvent, QObject, QSignalBlocker, QSize, Qt, Signal
from PySide6.QtGui import QIcon, QPainter
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    Action,
    BodyLabel,
    CheckBox,
    ComboBox,
    DoubleSpinBox,
    FluentIconBase,
    LineEdit,
    PushButton,
    RoundMenu,
    SimpleCardWidget,
    SpinBox,
    SplitToolButton,
    ToolButton,
    ToolTipFilter,
    ToolTipPosition,
    TransparentToolButton,
    themeColor,
)
from qfluentwidgets import FluentIcon as FIF
from qfluentwidgets.components.settings.setting_card import SettingIconWidget

from app import (
    mediator,
    team_toggle_button_group,
    toggle_button_group,
)
from app.common.bindings import FieldObserver, show_spin_value
from app.common.icons import AppIcons, LiveColoredIcon
from app.common.theme import Radius, Spacing, theme_palette
from app.common.value_store import ValueStore
from module.config import cfg
from module.game_data.sinners import SINNER_BY_KEY


class BaseLayout(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent=parent)
        self.hBoxLayout = QHBoxLayout(self)

        # 初始化布局
        self.hBoxLayout.setSpacing(0)
        self.hBoxLayout.setContentsMargins(0, 0, 0, 0)
        self.hBoxLayout.setAlignment(Qt.AlignCenter)


class BaseSettingLayout(SimpleCardWidget):
    def __init__(self, box_type=0, parent=None):
        super().__init__(parent=parent)
        self.setContentsMargins(Spacing.S, Spacing.S, Spacing.S, Spacing.S)
        if box_type == 0:
            pass
        elif box_type == 1:
            self.BoxLayout = QHBoxLayout(self)
            self.BoxLayout.setContentsMargins(0, 0, 0, 0)
        else:
            self.BoxLayout = QVBoxLayout(self)
            self.BoxLayout.setContentsMargins(0, 0, 0, 0)

    def _border_color(self):
        return theme_palette().border_group

    def paintEvent(self, event):
        with QPainter(self) as painter:
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setBrush(self.backgroundColor)
            painter.setPen(self._border_color())
            rect = self.rect().toRectF().adjusted(0.5, 0.5, -0.5, -0.5)
            painter.drawRoundedRect(rect, self.borderRadius, self.borderRadius)

    def add(self, tool):
        if isinstance(tool, QWidget):
            self.BoxLayout.addWidget(tool)
        elif isinstance(tool, QVBoxLayout):
            self.BoxLayout.addLayout(tool)
        elif isinstance(tool, QHBoxLayout):
            self.BoxLayout.addLayout(tool)
        elif isinstance(tool, QGridLayout):
            self.BoxLayout.addLayout(tool)


class RightClickCheckBox(CheckBox):
    right_clicked = False

    def mousePressEvent(self, e):
        if e.button() == Qt.RightButton:
            self.right_clicked = True

        return super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.RightButton:
            self.setChecked(not self.isChecked())
        self.right_clicked = False
        return super().mouseReleaseEvent(e)


class BaseCheckBox(BaseLayout):
    def __init__(
        self,
        config_name,
        icon: Union[str, QIcon, FluentIconBase, None],
        title,
        parent=None,
        center=True,
        icon_size=16,
        tips=None,
        temporary=False,
        store: ValueStore | None = None,
        trailing_space=True,
    ):
        super().__init__(parent=parent)
        self.config_name = config_name
        self.setObjectName(config_name)
        self.temporary = temporary
        self._explicit_store = store is not None
        self.store: ValueStore = store if store is not None else cfg

        if icon:
            self.iconLabel = SettingIconWidget(icon, self)
            self.iconLabel.setFixedSize(icon_size, icon_size)
            self.hBoxLayout.addWidget(self.iconLabel, 0, Qt.AlignLeft)
            self.hBoxLayout.addSpacing(Spacing.XS)

        self.check_box_title = title
        self.tips = tips
        self.check_box = RightClickCheckBox(title, self)
        self.check_box.installEventFilter(ToolTipFilter(self.check_box, position=ToolTipPosition.TOP_LEFT))

        self.hBoxLayout.addWidget(self.check_box, 0, Qt.AlignLeft)
        if trailing_space:
            self.hBoxLayout.addSpacing(Spacing.L)
        if not center:
            self.hBoxLayout.setAlignment(Qt.AlignLeft)

        if store is not None:
            FieldObserver(self, store, config_name, self.load)
            self.load()
        else:
            self._load_initial_state()
        self.check_box.toggled.connect(self.on_toggle)

    def _load_initial_state(self) -> None:
        value = cfg.get_value(self.config_name)
        if value is not None:
            if self.temporary and value < 2:
                self.check_box.setChecked(False)
                self.on_toggle(False)
            else:
                self.check_box.setChecked(value)
        elif "the_team_" in self.config_name:
            number = int(self.config_name.split("_")[-1])
            teams_be_select = cfg.get_value("teams_be_select")
            if number <= len(teams_be_select) and teams_be_select[number - 1] is True:
                self.check_box.setChecked(True)
        elif self.config_name in SINNER_BY_KEY:
            mediator.sinner_be_selected.emit()

    def load(self) -> None:
        value = self.store.get_value(self.config_name)
        with QSignalBlocker(self.check_box):
            self.check_box.setChecked(bool(value))

    def set_checked(self, checked):
        self.check_box.toggled.disconnect(self.on_toggle)
        try:
            self.check_box.setChecked(bool(checked))
        finally:
            self.check_box.toggled.connect(self.on_toggle)

    def set_box_enabled(self, b: bool):
        self.check_box.setEnabled(b)

    def set_check_false(self):
        self.check_box.setChecked(False)

    def set_check_true(self):
        self.check_box.setChecked(True)

    def on_toggle(self, checked):
        if self._explicit_store or cfg.get_value(self.config_name) is not None:
            if self.temporary and self.check_box.right_clicked:
                checked = 2 * checked
            self.store.set_value(self.config_name, checked)
            if self._explicit_store:
                self.load()
        elif self.config_name.startswith("the_team_"):
            team_num = int(self.config_name.split("_")[-1])
            cfg.set_team_enabled(team_num, checked)
            mediator.refresh_teams_order.emit()
        elif self.config_name.startswith("autodaily"):
            mediator.autodaily_setting.emit(self.config_name)
        else:
            data_dict = {self.config_name: checked}
            self.send_switch_signal(data_dict)

    def send_switch_signal(self, target: dict):
        mediator.team_setting.emit(target)

    def retranslateUi(self):
        self.check_box.setText(self.tr(self.check_box_title))
        if self.tips is not None:
            self.check_box.setToolTip(self.tr(self.tips))


class BaseButton(BaseLayout):
    def __init__(self, config_name, parent=None):
        super().__init__(parent=parent)
        self.config_name = config_name
        self.setObjectName(config_name)


class NormalTextButton(BaseButton):
    clicked = Signal()

    def __init__(self, button_text, config_name, tactics=1, parent=None):
        super().__init__(config_name, parent=parent)

        self.text = button_text
        self.button = PushButton(button_text, self)
        if tactics == 1:
            self.button.setSizePolicy(
                QSizePolicy.Expanding,  # 水平方向自动扩展
                QSizePolicy.Fixed,  # 垂直方向固定
            )
        self.hBoxLayout.addWidget(self.button)
        self.button.clicked.connect(self.clicked)

    def get_text(self):
        return self.button.text()

    def set_text(self, text):
        self.button.setText(text)

    def be_click(self):
        self.button.click()

    def retranslateUi(self):
        self.button.setText(self.tr(self.text))


class ToSettingButton(BaseButton):
    def __init__(
        self,
        config_name,
        icon: Union[str, QIcon, FluentIconBase, None] = AppIcons.SETTING,
        parent=None,
    ):
        super().__init__(config_name, parent=parent)

        self.button = SplitToolButton(icon, self)
        if icon is AppIcons.SETTING:
            use_gear_icon(self.button.button)

        self.menu = RoundMenu(parent=self)
        self.edit_name = Action(FIF.EDIT, "命名")
        self.del_action = Action(FIF.DELETE, "删除")
        self.copy_settings = Action(FIF.COPY, "复制")
        self.paste_settings = Action(FIF.PASTE, "粘贴")
        self.menu.addAction(self.edit_name)
        self.menu.addAction(self.del_action)
        self.menu.addAction(self.copy_settings)
        self.menu.addAction(self.paste_settings)
        self.button.setFlyout(self.menu)

        team_toggle_button_group.append(self.button)

        self.button.clicked.connect(self.on_click)

        self.hBoxLayout.addWidget(self.button)

    def on_click(self):
        for button in team_toggle_button_group:
            if button == self.button:
                self.send_switch_signal(self.config_name)

    def send_switch_signal(self, target: str):
        mediator.switch_team_setting.emit(target)

    def retranslateUi(self):
        self.edit_name.setText(self.tr("命名"))
        self.del_action.setText(self.tr("删除"))
        self.copy_settings.setText(self.tr("复制"))
        self.paste_settings.setText(self.tr("粘贴"))


# 齿轮图形占 svg 宽度的 5/6，22px 时画出来约 18px，和 CheckBox 的勾选框一样大；
# 用 20px 版 svg 是因为 16px 版放大后线条偏粗
GEAR_ICON_SIZE = 22


class _GearIconFilter(QObject):
    def eventFilter(self, button, event):
        if event.type() == QEvent.Enter:
            _sync_gear_icon(button, hovered=True)
        elif event.type() in (QEvent.Leave, QEvent.Hide):
            _sync_gear_icon(button, hovered=False)
        return False


_GEAR_REST = LiveColoredIcon(AppIcons.SETTING, lambda: theme_palette().icon_secondary)
_GEAR_HOVER = LiveColoredIcon(AppIcons.SETTING, themeColor)
_GEAR_SELECTED = LiveColoredIcon(AppIcons.SETTING_FILLED, themeColor)


def _sync_gear_icon(button: ToolButton, hovered: bool) -> None:
    if button.isChecked():
        button.setIcon(_GEAR_SELECTED)
    else:
        button.setIcon(_GEAR_HOVER if hovered and button.isEnabled() else _GEAR_REST)


def use_gear_icon(button: ToolButton) -> None:
    """齿轮平时画灰色空心，鼠标移上去时画强调色空心，选中时画强调色实心"""
    button.setIconSize(QSize(GEAR_ICON_SIZE, GEAR_ICON_SIZE))
    _sync_gear_icon(button, hovered=False)
    button._gear_icon_filter = _GearIconFilter(button)
    button.installEventFilter(button._gear_icon_filter)
    button.toggled.connect(lambda: _sync_gear_icon(button, hovered=button.underMouse()))


class HoverRow(QFrame):
    """整行反馈悬停和当前设置页，勾选状态仍由复选框表示。"""

    selected = False

    def set_selected(self, selected):
        self.selected = selected
        self.update()

    def enterEvent(self, e):
        self.update()
        super().enterEvent(e)

    def leaveEvent(self, e):
        self.update()
        super().leaveEvent(e)

    def paintEvent(self, e):
        super().paintEvent(e)
        if not self.selected and not self.underMouse():
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(Qt.NoPen)
        palette = theme_palette()
        painter.setBrush(palette.farming_tint if self.selected else palette.fill_hover)
        painter.drawRoundedRect(self.rect(), Radius.CONTROL, Radius.CONTROL)
        if self.selected:
            painter.setBrush(themeColor())
            painter.drawRoundedRect(0, (self.height() - 20) // 2, 3, 20, 1.5, 1.5)


class ChangePageButton(BaseButton):
    def __init__(
        self,
        config_name,
        icon: Union[str, QIcon, FluentIconBase, None] = AppIcons.SETTING,
        parent=None,
    ):
        super().__init__(config_name, parent=parent)

        # 不用 ToggleToolButton：它选中时铺满强调色底，齿轮选中时自己画成强调色实心
        self.button = TransparentToolButton(icon, self)
        self.button.setCheckable(True)
        if icon is AppIcons.SETTING:
            use_gear_icon(self.button)
        toggle_button_group[config_name] = self.button
        self.button.clicked.connect(self.on_click)

        self.hBoxLayout.addWidget(self.button)

    def on_click(self):
        for d, button in toggle_button_group.items():
            if button == self.button:
                button.setChecked(True)
                self.send_switch_signal(self.config_name)
            else:
                button.setChecked(False)

    def send_switch_signal(self, target: str):
        mediator.switch_page.emit(target)


class SettingTeamsButton(BaseButton):
    def __init__(
        self,
        config_name,
        icon: Union[str, QIcon, FluentIconBase, None] = AppIcons.SETTING,
        parent=None,
    ):
        super().__init__(config_name, parent=parent)

        self.button = ToolButton(icon, self)
        if icon is AppIcons.SETTING:
            use_gear_icon(self.button)
        self.button.clicked.connect(self.on_click)

        self.hBoxLayout.addWidget(self.button)

    def on_click(self):
        pass


class BaseLabel(BaseLayout):
    def __init__(self, config_name, parent=None):
        super().__init__(parent=parent)
        self.config_name = config_name
        self.label = BodyLabel(config_name)
        self.text = config_name
        self.hBoxLayout.addWidget(self.label, Qt.AlignLeft)
        self.hBoxLayout.setContentsMargins(Spacing.XS, 0, 0, 0)

    def add_icon(self, icon):
        self.iconLabel = SettingIconWidget(icon, self)
        self.iconLabel.setFixedSize(20, 20)
        self.hBoxLayout.insertWidget(0, self.iconLabel)
        self.hBoxLayout.insertSpacing(1, Spacing.L)

    def retranslateUi(self):
        self.label.setText(self.tr(self.text))

    def setText(self, text):
        self.label.setText(text)
        self.label.repaint()


class RightClickComboBox(ComboBox):
    RightClicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent=parent)
        self.right_clicked = False

    def mousePressEvent(self, e):
        self.right_clicked = False
        return super().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        super().mouseReleaseEvent(e)
        if e.button() == Qt.RightButton and self.dropMenu is not None:
            self.right_clicked = True
            self.RightClicked.emit()


class BaseComboBox(BaseLayout):
    def __init__(
        self,
        config_name: str,
        combo_box_width: int | None = None,
        parent=None,
        store: ValueStore | None = None,
    ):
        super().__init__(parent=parent)
        self.setObjectName(config_name)
        self.config_name = config_name
        self._explicit_store = store is not None
        self.store: ValueStore = store if store is not None else cfg
        self.items = None
        self.item_text = None
        self.combo_box = RightClickComboBox(self)
        self.hBoxLayout.addWidget(self.combo_box, stretch=1)
        self.installEventFilter(ToolTipFilter(self, position=ToolTipPosition.TOP_LEFT))
        if combo_box_width and isinstance(combo_box_width, int):
            self.combo_box.setFixedWidth(combo_box_width)

        if store is not None:
            FieldObserver(self, store, config_name, self.load)

        self.combo_box.currentIndexChanged.connect(self.on_change)

    def load(self) -> None:
        if not self.items:
            return
        saved_value = self.store.get_value(self.config_name)
        index = next((i for i, value in enumerate(self.items.values()) if value == saved_value), -1)
        if index < 0 and not self._explicit_store:
            return
        with QSignalBlocker(self.combo_box):
            self.combo_box.setCurrentIndex(index)

    def add_items(self, items, item_text: Callable[["BaseComboBox", Any], str] | None = None):
        """item_text 用选项的值生成译文，用于带数字、不能逐条翻译的选项。"""
        self.item_text = item_text
        self.items = items
        with QSignalBlocker(self.combo_box):
            self.combo_box.addItems(items)
        self.load()

    def times_text(self, count: int) -> str:
        # lupdate 只把 self.tr 的带数量写法识别为复数条目
        return self.tr("%n 次", "", count)

    def on_change(self, index):
        if not self.items or not 0 <= index < len(self.items):
            return
        value = list(self.items.values())[index]
        if self._explicit_store or cfg.get_value(self.config_name) is not None:
            self.store.set_value(self.config_name, value)
            if self._explicit_store:
                self.load()
        else:
            self.send_switch_signal({self.config_name: value})

    def set_value(self, value):
        for index, item_value in enumerate(self.items.values()):
            if item_value == value:
                self.combo_box.setCurrentIndex(index)
                return

    def set_box_enabled(self, b: bool):
        self.combo_box.setEnabled(b)

    def send_switch_signal(self, target: dict):
        mediator.team_setting.emit(target)

    def retranslateUi(self):
        if self.items:
            for index, (key, value) in enumerate(self.items.items()):
                text = self.item_text(self, value) if self.item_text else self.tr(key)
                self.combo_box.setItemText(index, text)
        if self.toolTip():
            self.setToolTip(self.tr(self.toolTip()))


def keep_arrows_out_of_tab_order(spin_box: QWidget) -> None:
    for arrow in spin_box.findChildren(QToolButton):
        arrow.setFocusPolicy(Qt.NoFocus)


class BaseSpinBox(BaseLayout):
    def __init__(
        self, config_name, parent=None, double=False, min_value=0, min_step=1, store: ValueStore | None = None
    ):
        super().__init__(parent=parent)
        self.config_name = config_name
        self._explicit_store = store is not None
        self.store: ValueStore = store if store is not None else cfg
        if double:
            self.spin_box = DoubleSpinBox(self)
            min_value = 0.01
            min_step = 0.01
        else:
            self.spin_box = SpinBox(self)
        self.hBoxLayout.addWidget(self.spin_box, stretch=1)
        self.spin_box.setMinimum(min_value)
        self.spin_box.setSingleStep(min_step)
        self.spin_box.setAlignment(Qt.AlignCenter)
        keep_arrows_out_of_tab_order(self.spin_box)

        if store is not None:
            FieldObserver(self, store, config_name, self.load)

        self.load()
        self.spin_box.valueChanged.connect(self.value_changed)

    def load(self) -> None:
        value = self.store.get_value(self.config_name)
        if value is not None or self._explicit_store:
            with QSignalBlocker(self.spin_box):
                show_spin_value(self.spin_box, value)

    def value_changed(self):
        if self._explicit_store or cfg.get_value(self.config_name) is not None:
            self.store.set_value(self.config_name, self.spin_box.value())
            if self._explicit_store:
                self.load()


class BaseLineEdit(BaseLayout):
    def __init__(self, config_name, parent=None):
        super().__init__(parent=parent)
        self.config_name = config_name
        self.setObjectName(config_name)
        self.line_edit = LineEdit(self)
        self.hBoxLayout.addWidget(self.line_edit, stretch=1)
        self.line_edit.textChanged.connect(self.text_changed)

    def text_changed(self, text):
        mediator.team_setting.emit({self.config_name: text})

    def setText(self, text):
        self.line_edit.blockSignals(True)
        self.line_edit.setText(text)
        self.line_edit.blockSignals(False)
