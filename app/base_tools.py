from typing import Callable, Union

from PySide6.QtCore import QSignalBlocker, Qt, Signal
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QSizePolicy,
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
    SpinBox,
    SplitToolButton,
    ToggleToolButton,
    ToolButton,
    ToolTipFilter,
    ToolTipPosition,
    isDarkTheme,
    qconfig,
)
from qfluentwidgets import FluentIcon as FIF
from qfluentwidgets.components.settings.setting_card import SettingIconWidget

from app import *
from app.common.value_store import ValueStore
from app.common.ui_config import get_setting_layout_style
from module.config import cfg


class BaseLayout(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent=parent)
        self.hBoxLayout = QHBoxLayout(self)

        # 初始化布局
        self.hBoxLayout.setSpacing(0)
        self.hBoxLayout.setContentsMargins(0, 0, 0, 0)
        self.hBoxLayout.setAlignment(Qt.AlignCenter)


class BaseSettingLayout(QFrame):
    def __init__(self, box_type=0, parent=None):
        super().__init__(parent=parent)
        if box_type == 0:
            pass
        elif box_type == 1:
            self.BoxLayout = QHBoxLayout(self)
            self.BoxLayout.setContentsMargins(0, 0, 0, 0)
        else:
            self.BoxLayout = QVBoxLayout(self)
            self.BoxLayout.setContentsMargins(0, 0, 0, 0)

        # 监听主题变化
        self._apply_theme_style()
        qconfig.themeChanged.connect(self._apply_theme_style)

    def _apply_theme_style(self):
        style = get_setting_layout_style(isDarkTheme())
        self.setStyleSheet(
            f"""
            BaseSettingLayout {{
                border: {style["border"]}; /* 边框 */
                border-radius: 5px; /* 圆角 */
                padding: 10px;   /* 内边距 */
                background-color: transparent; /* 背景透明 */
            }}
        """
        )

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
    ):
        super().__init__(parent=parent)
        self.config_name = config_name
        self.setObjectName(config_name)
        self.temporary = temporary
        self._explicit_store = store is not None
        self.store: ValueStore = store if store is not None else cfg
        rebound = getattr(self.store, "rebound", None)
        if rebound is not None:
            rebound.connect(self.load)

        if icon:
            self.iconLabel = SettingIconWidget(icon, self)
            self.iconLabel.setFixedSize(icon_size, icon_size)
            self.hBoxLayout.addWidget(self.iconLabel, 0, Qt.AlignLeft)
            self.hBoxLayout.addSpacing(5)

        self.check_box_title = title
        self.tips = tips
        self.check_box = RightClickCheckBox(title, self)
        self.check_box.installEventFilter(
            ToolTipFilter(self.check_box, showDelay=0, position=ToolTipPosition.BOTTOM_LEFT)
        )

        self.hBoxLayout.addWidget(self.check_box, 0, Qt.AlignLeft)
        self.hBoxLayout.addSpacing(16)
        if not center:
            self.hBoxLayout.setAlignment(Qt.AlignLeft)

        if self._explicit_store:
            self.load()
        elif cfg.get_value(self.config_name) is not None:
            if temporary and cfg.get_value(self.config_name) < 2:
                self.check_box.setChecked(False)
                self.on_toggle(False)
            else:
                self.check_box.setChecked(cfg.get_value(self.config_name))
        elif "the_team_" in self.config_name:
            number = int(self.config_name.split("_")[-1])
            teams_be_select = cfg.get_value("teams_be_select")
            if number <= len(teams_be_select) and teams_be_select[number - 1] is True:
                self.check_box.setChecked(True)
        elif self.config_name in all_sinners_name:
            mediator.sinner_be_selected.emit()

        self.check_box.toggled.connect(self.on_toggle)

    def load(self) -> None:
        value = self.store.get_value(self.config_name)
        with QSignalBlocker(self.check_box):
            self.check_box.setChecked(bool(value))

    def set_checked(self, checked):
        with QSignalBlocker(self.check_box):
            self.check_box.setChecked(bool(checked))

    def set_box_enabled(self, b: bool):
        self.check_box.setEnabled(b)

    def set_check_false(self):
        self.check_box.setChecked(False)

    def set_check_true(self):
        self.check_box.setChecked(True)

    def on_toggle(self, checked):
        right_clicked = self.check_box.right_clicked
        if self._explicit_store:
            value = 2 * checked if self.temporary and right_clicked else checked
            if self.store.set_value(self.config_name, value) is False:
                self.load()
            return
        if cfg.get_value(self.config_name) is not None:
            if self.temporary and right_clicked is True:
                checked = 2 * checked
            cfg.set_value(self.config_name, checked)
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
        self.setFixedHeight(100)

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
        icon: Union[str, QIcon, FluentIconBase, None] = FIF.SETTING,
        parent=None,
    ):
        super().__init__(config_name, parent=parent)

        self.setFixedHeight(30)
        self.setFixedWidth(50)

        self.button = SplitToolButton(icon, self)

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


class ChangePageButton(BaseButton):
    def __init__(
        self,
        config_name,
        icon: Union[str, QIcon, FluentIconBase, None] = FIF.SETTING,
        parent=None,
    ):
        super().__init__(config_name, parent=parent)

        self.setFixedHeight(30)
        self.setFixedWidth(50)

        self.button = ToggleToolButton(icon, self)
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
        icon: Union[str, QIcon, FluentIconBase, None] = FIF.SETTING,
        parent=None,
    ):
        super().__init__(config_name, parent=parent)

        self.setFixedHeight(30)
        self.setFixedWidth(50)

        self.button = ToolButton(icon, self)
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
        self.label.setFont(QFont("Microsoft YaHei UI", 12))
        if cfg.zoom_scale != 0:
            self.label.setStyleSheet("font-size: 16px;")
        self.hBoxLayout.addWidget(self.label, Qt.AlignLeft)
        self.hBoxLayout.setContentsMargins(5, 0, 0, 0)
        self.setFixedHeight(25)

        self.__on_theme_changed()
        qconfig.themeChanged.connect(self.__on_theme_changed)

    def add_icon(self, icon):
        self.iconLabel = SettingIconWidget(icon, self)
        self.iconLabel.setFixedSize(20, 20)
        self.hBoxLayout.insertWidget(0, self.iconLabel)
        self.hBoxLayout.insertSpacing(1, 16)

    def retranslateUi(self):
        self.label.setText(self.tr(self.text))

    def setText(self, text):
        self.label.setText(text)
        self.label.repaint()

    def __on_theme_changed(self, theme: str = "AUTO"):
        # Preserve zoom-based font size when updating theme-dependent color
        base_style = ""
        if cfg.zoom_scale != 0:
            base_style += "font-size: 16px; "
        if isDarkTheme():
            self.label.setStyleSheet(f"{base_style}color: white;")
        else:
            self.label.setStyleSheet(f"{base_style}color: black;")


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
        tool_tip_delay: int = 0,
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
        self.setFixedHeight(30)
        self.installEventFilter(ToolTipFilter(self, showDelay=tool_tip_delay, position=ToolTipPosition.BOTTOM_LEFT))
        if combo_box_width and isinstance(combo_box_width, int):
            self.combo_box.setFixedWidth(combo_box_width)

        rebound = getattr(self.store, "rebound", None)
        if rebound is not None:
            rebound.connect(self.load)

        self.combo_box.currentIndexChanged.connect(self.on_change)

    def load(self) -> None:
        if not self.items:
            return
        saved_value = self.store.get_value(self.config_name)
        if saved_value is None:
            return
        with QSignalBlocker(self.combo_box):
            for i, (_, value) in enumerate(self.items.items()):
                if value == saved_value:
                    self.combo_box.setCurrentIndex(i)
                    break

    def add_items(self, items, item_text: Callable[["BaseComboBox", int], str] | None = None):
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
        items_list = list(self.items.items())
        value = items_list[index][1]
        if self._explicit_store:
            if self.store.set_value(self.config_name, value) is False:
                self.load()
            return
        if cfg.get_value(self.config_name) is not None:
            cfg.set_value(self.config_name, value)
        else:
            self.send_switch_signal({self.config_name: value})

    def set_options(self, index):
        self.combo_box.setCurrentIndex(index)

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


class BaseSpinBox(BaseLayout):
    def __init__(
        self,
        config_name,
        parent=None,
        double=False,
        min_value=0,
        min_step=1,
        store: ValueStore | None = None,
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
        self.setFixedHeight(50)
        self.spin_box.setMinimum(min_value)
        self.spin_box.setSingleStep(min_step)
        self.spin_box.setAlignment(Qt.AlignCenter)

        rebound = getattr(self.store, "rebound", None)
        if rebound is not None:
            rebound.connect(self.load)

        self.load()
        self.spin_box.valueChanged.connect(self.value_changed)

    def load(self) -> None:
        value = self.store.get_value(self.config_name)
        if value is not None:
            with QSignalBlocker(self.spin_box):
                self.spin_box.setValue(value)

    def value_changed(self):
        if self._explicit_store:
            if self.store.set_value(self.config_name, self.spin_box.value()) is False:
                self.load()
            return
        if cfg.get_value(self.config_name) is not None:
            cfg.set_value(self.config_name, self.spin_box.value())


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
