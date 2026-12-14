import base64
import datetime
from typing import Callable, Union

import pyperclip
from PySide6.QtCore import (
    QT_TRANSLATE_NOOP,
    QEasingCurve,
    QObject,
    QPropertyAnimation,
    QRect,
    QRectF,
    QSize,
    Qt,
    QTime,
    QUrl,
    Signal,
)
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QIcon,
    QKeyEvent,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPixmap,
)
from PySide6.QtWidgets import (
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    BodyLabel,
    ComboBox,
    FluentIconBase,
    FlyoutViewBase,
    IndicatorPosition,
    InfoBarPosition,
    LineEdit,
    MessageBox,
    PopupTeachingTip,
    PrimaryPushButton,
    PrimaryPushSettingCard,
    ProgressBar,
    PushButton,
    PushSettingCard,
    SettingCard,
    SettingCardGroup,
    SimpleCardWidget,
    SwitchButton,
    TeachingTipTailPosition,
    TimePicker,
    ToolTipFilter,
    ToolTipPosition,
    TransparentToolButton,
    qconfig,
    setCustomStyleSheet,
    setFont,
)
from qfluentwidgets import FluentIcon as FIF

from app import mediator, task_check_box, team_toggle_button_group
from app.base_tools import (
    GEAR_ICON_SIZE,
    BaseCheckBox,
    BaseComboBox,
    BaseLabel,
    BaseSpinBox,
    ChangePageButton,
    HoverRow,
    ToSettingButton,
)
from app.card.messagebox_custom import (
    BaseInfoBar,
    MessageBoxDate,
    MessageBoxEdit,
    MessageBoxSpinbox,
)
from app.common.font_manager import font_manager
from app.common.icons import AppIcons, LiveColoredIcon
from app.common.theme import FontSize, Spacing, attention_markup, on_accent, theme_palette
from app.common.value_store import ValueStore
from app.language_manager import LanguageManager
from app.observe_ego_gift_selection import (
    OBSERVE_COL_VALUES,
    OBSERVE_LEVEL_VALUES,
    OBSERVE_ROW_VALUES,
    ObserveGiftSelection,
)
from app.workers.update import check_update
from module.config import cfg
from module.logger import log
from module.my_error.my_error import settingsTypeError
from module.system.scheduler import ScheduleHelper
from module.system.secret_store import decrypt_string, encrypt_string

# 一键长草任务列表的行：排得紧凑好放下更多任务；左边多留一点，悬停浅底不贴着勾选框
TASK_ROW_HEIGHT = 32
TASK_ROW_MARGINS = (Spacing.S, 0, Spacing.XS, 0)
TASK_ROW_BUTTON_SIZE = TASK_ROW_HEIGHT - Spacing.XS


def fit_task_row_button(button: TransparentToolButton) -> None:
    button.setFixedSize(TASK_ROW_BUTTON_SIZE, TASK_ROW_BUTTON_SIZE)
    # 整行悬停时已经有浅底，按钮自己再画一块底会叠成一个方框
    qss = "TransparentToolButton:hover, TransparentToolButton:pressed { background-color: transparent; }"
    setCustomStyleSheet(button, qss, qss)


class CheckBoxWithButton(HoverRow):
    def __init__(
        self,
        check_box_name,
        check_box_title,
        check_box_icon: Union[str, QIcon, FluentIconBase, None],
        button_name: str | None,
        parent=None,
        tips: str | None = None,
    ):
        """button_name 为 None 时这一项没有设置页，右边放一个问号，悬停显示 tips"""
        super().__init__(parent)
        self.setFixedHeight(TASK_ROW_HEIGHT)
        self.hBoxLayout = QHBoxLayout(self)
        self.hBoxLayout.setContentsMargins(*TASK_ROW_MARGINS)
        self.box_text = check_box_title
        self.tips = tips
        self.box = BaseCheckBox(check_box_name, check_box_icon, check_box_title, parent=self, center=False)
        # BaseCheckBox 末尾有 16px 固定空白；这里勾选框已经占满齿轮左边的宽度，留着它窄栏里会先把文字挤掉
        trailing = self.box.hBoxLayout.itemAt(self.box.hBoxLayout.count() - 1)
        if trailing.spacerItem() is not None:
            self.box.hBoxLayout.removeItem(trailing)
        if button_name is None:
            self.button = TransparentToolButton(
                LiveColoredIcon(AppIcons.QUESTION_CIRCLE, lambda: theme_palette().icon_secondary), self
            )
            self.button.setIconSize(QSize(GEAR_ICON_SIZE, GEAR_ICON_SIZE))
            self.button.installEventFilter(ToolTipFilter(self.button, showDelay=0, position=ToolTipPosition.TOP))
            self.button.setToolTip(self.tr(tips))
            tool_button = self.button
        else:
            self.button = ChangePageButton(button_name, parent=self)
            tool_button = self.button.button
        fit_task_row_button(tool_button)
        self.hBoxLayout.addWidget(self.box, stretch=1)
        self.hBoxLayout.addWidget(self.button)
        task_check_box.append(self.box.check_box)

    def set_box_enabled(self, b: bool):
        self.box.set_box_enabled(b)

    def retranslateUi(self):
        self.box.check_box.setText(self.tr(self.box_text))
        if self.tips is not None:
            self.button.setToolTip(self.tr(self.tips))


class CheckBoxWithComboBox(QFrame):
    def __init__(
        self,
        check_box_name,
        check_box_title,
        check_box_icon: Union[str, QIcon, FluentIconBase, None],
        combo_box_name,
        combo_box_width=None,
        tips=None,
        parent=None,
        store: ValueStore | None = None,
    ):
        super().__init__(parent)
        # self.setFixedHeight(80)
        self._store = store
        self.additional_combo_box = None
        self.hBoxLayout = QHBoxLayout(self)
        self.box_text = check_box_title
        self.box = BaseCheckBox(
            check_box_name, check_box_icon, check_box_title, parent=self, center=False, tips=tips, store=store
        )
        self.box.setFixedWidth(150)
        self.combo_box = BaseComboBox(combo_box_name, combo_box_width, store=store)
        self.combo_box.setFixedWidth(300)
        self.hBoxLayout.addWidget(self.box, Qt.AlignLeft)
        self.hBoxLayout.addWidget(self.combo_box)
        self.hBoxLayout.setAlignment(Qt.AlignCenter)

    def add_combobox(self, config_name, combo_box_width=None):
        self.additional_combo_box = BaseComboBox(config_name, combo_box_width, store=self._store)
        self.hBoxLayout.addWidget(self.additional_combo_box)

    def add_items(self, items, item_text=None):
        self.combo_box.add_items(items, item_text)
        self.items = items

    def add_times_for_additional(self, items):
        try:
            self.additional_combo_box.add_items(items)
        except AttributeError:
            pass

    def retranslateUi(self):
        self.box.check_box.setText(self.tr(self.box_text))
        self.combo_box.retranslateUi()
        if self.additional_combo_box:
            self.additional_combo_box.retranslateUi()


class LabelWithComboBox(QFrame):
    def __init__(
        self,
        label_text,
        config_name,
        items,
        vbox=True,
        parent=None,
        tips: str | None = None,
        store: ValueStore | None = None,
    ):
        super().__init__(parent)
        self.setObjectName(config_name)

        self.text = label_text
        self.items = items

        if vbox:
            self.layout_ = QVBoxLayout(self)
        else:
            self.layout_ = QHBoxLayout(self)
        self.layout_.setContentsMargins(0, 0, 0, 0)
        self.label = BaseLabel(label_text)
        self.combo_box = BaseComboBox(config_name, store=store)
        self.combo_box.add_items(items)
        self.layout_.addWidget(self.label)
        if vbox is not True:
            self.layout_.addSpacing(Spacing.S)
        self.layout_.addWidget(self.combo_box, Qt.AlignmentFlag.AlignLeft)
        self.layout_.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

        if tips:
            self.setToolTip(tips)
            self.installEventFilter(ToolTipFilter(self))

    def add_items(self, items):
        self.combo_box.add_items(items)

    def retranslateUi(self):
        self.label.label.setText(self.tr(self.text))
        self.combo_box.retranslateUi()


class LabelWithSpinBox(QFrame):
    def __init__(
        self,
        label_text,
        box_name,
        parent=None,
        double=False,
        min_value=0.1,
        min_step=0.01,
        tips: str | None = None,
        store: ValueStore | None = None,
    ):
        super().__init__(parent)
        self.vbox_layout = QVBoxLayout(self)
        self.vbox_layout.setContentsMargins(0, 0, 0, 0)
        self.tips = tips
        self.text = label_text
        self.label = BaseLabel(label_text)
        self.box = BaseSpinBox(box_name, double=double, min_value=min_value, min_step=min_step, store=store)
        self.vbox_layout.addWidget(self.label)
        self.vbox_layout.addWidget(self.box)
        self.vbox_layout.setAlignment(Qt.AlignCenter)
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)

        if tips:
            self.setToolTip(tips)
            self.installEventFilter(ToolTipFilter(self))

    def retranslateUi(self):
        self.label.label.setText(self.tr(self.text))
        if self.tips:
            self.setToolTip(self.tr(self.tips))


class MirrorSpinBox(QFrame):
    def __init__(
        self, label_text, box_name, parent=None, double=False, min_value=0, min_step=1, store: ValueStore | None = None
    ):
        super().__init__(parent)
        self.box_layout = QHBoxLayout(self)
        self.box_layout.setContentsMargins(0, 0, 0, 0)
        self.text = label_text
        self.label = BaseLabel(label_text)
        setFont(self.label.label, FontSize.BODY_LARGE)
        self.box = BaseSpinBox(box_name, double=double, min_value=min_value, min_step=min_step, store=store)
        self.box_layout.addWidget(self.label, stretch=1)
        self.box_layout.addWidget(self.box, stretch=2)

    def retranslateUi(self):
        self.label.label.setText(self.tr(self.text))


class MirrorTeamCombination(QFrame):
    def __init__(
        self,
        team_number: int,
        check_box_name,
        check_box_icon: Union[str, QIcon, FluentIconBase, None],
        button_name,
        parent=None,
    ):
        super().__init__(parent)
        self.setObjectName(f"team_{team_number}")

        self.hBoxLayout = QHBoxLayout(self)
        self.hBoxLayout.setContentsMargins(0, Spacing.XS, 0, Spacing.XS)
        self.hBoxLayout.setSpacing(Spacing.S)
        self.team_number = team_number
        self.box = BaseCheckBox(check_box_name, check_box_icon, self._title(team_number), parent=self, center=False)
        self.button = ToSettingButton(button_name, parent=self)

        self.remark_name = LineEdit()
        self.remark_name.setPlaceholderText("备注名")
        self.remark_name.textChanged.connect(self.remark_name_changed)

        # 只显示勾选后的出战顺序，不可编辑，不该抢焦点
        self.order = LineEdit()
        self.order.setAlignment(Qt.AlignCenter)
        self.order.setReadOnly(True)
        self.order.setFocusPolicy(Qt.NoFocus)
        self.order.setPlaceholderText("-")
        self.order.setFixedWidth(48)
        self.order.setToolTip(self.tr("出战顺序"))
        self.order.installEventFilter(ToolTipFilter(self.order, showDelay=300, position=ToolTipPosition.TOP))
        # 设置按钮默认比输入框高，一行里要一样高
        self.button.button.setFixedHeight(self.remark_name.maximumHeight())

        self.hBoxLayout.addWidget(self.box)
        self.hBoxLayout.addWidget(self.remark_name, 1)
        self.hBoxLayout.addWidget(self.order)
        self.hBoxLayout.addWidget(self.button)

        self.button.edit_name.triggered.connect(self.edit_button_clicked)
        self.button.del_action.triggered.connect(self.delete_button_clicked)
        self.button.copy_settings.triggered.connect(self.copy_team_settings)
        self.button.paste_settings.triggered.connect(self.paste_team_settings)

        self.refresh_remark_name()
        self.retranslateUi()

    def copy_team_settings(self):
        setting = cfg.config.teams[f"{self.team_number}"].model_dump_json()
        setting = "||AALC_TEAM_SETTING||" + setting  # 添加标识符
        setting = base64.b64encode(setting.encode("utf-8")).decode("utf-8")
        pyperclip.copy(setting)
        BaseInfoBar.success(
            title=QT_TRANSLATE_NOOP("BaseInfoBar", "已复制到剪切板"),
            content="",
            orient=Qt.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP,
            duration=500,
            parent=self.parent().parent(),
        )

    def paste_team_settings(self):
        setting = pyperclip.paste().strip()
        try:
            setting = base64.b64decode(setting).decode("utf-8")
            if "||AALC_TEAM_SETTING||" not in setting:
                raise settingsTypeError("不是有效的AALC设置")
            setting = setting.replace("||AALC_TEAM_SETTING||", "", 1)
        except settingsTypeError:
            BaseInfoBar.error(
                title=QT_TRANSLATE_NOOP("BaseInfoBar", "该设置不属于 AALC"),
                content="",
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP,
                duration=500,
                parent=self.parent().parent(),
            )
            return
        except Exception:
            BaseInfoBar.error(
                title=QT_TRANSLATE_NOOP("BaseInfoBar", "不是有效的 AALC 设置"),
                content="",
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP,
                duration=500,
                parent=self.parent().parent(),
            )
            return

        data: dict = cfg.yaml.load(setting)
        from module.config import TeamSetting

        try:
            team_config = TeamSetting(**data)
        except Exception:
            BaseInfoBar.error(
                title=QT_TRANSLATE_NOOP("BaseInfoBar", "导入数据失败，可能是因为设置版本过旧或过新"),
                content="",
                orient=Qt.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP,
                duration=500,
                parent=self.parent().parent(),
            )
            return

        cfg.config.teams[f"{self.team_number}"] = team_config
        cfg.save()
        BaseInfoBar.success(
            title=QT_TRANSLATE_NOOP("BaseInfoBar", "已粘贴设置"),
            content="",
            orient=Qt.Horizontal,
            isClosable=True,
            position=InfoBarPosition.TOP,
            duration=500,
            parent=self.parent().parent(),
        )

    def remark_name_changed(self, text):
        cfg.config.teams[f"{self.team_number}"].remark_name = text
        cfg.save()

    def edit_button_clicked(self):
        name = cfg.config.teams[f"{self.team_number}"].remark_name
        if name is None:
            name = ""
        message_box = MessageBoxEdit(QT_TRANSLATE_NOOP("MessageBoxEdit", "设置备注名"), name, self.window())
        self.retranslateTempUi(message_box)
        if message_box.exec():
            new_name = str(message_box.getText())
            cfg.config.teams[f"{self.team_number}"].remark_name = new_name
            cfg.save()
            self.remark_name.setText(new_name)

    def delete_button_clicked(self):
        if len(team_toggle_button_group) > 1:
            team_toggle_button_group.remove(self.button.button)
            mediator.delete_team_setting.emit(f"team_{self.team_number}")

    def refresh_remark_name(self):
        name = cfg.config.teams.get(f"{self.team_number}", None)
        if name is not None:
            name = name.remark_name
            self.remark_name.setText(name)

    def retranslateUi(self):
        self.remark_name.setPlaceholderText(self.tr("备注名"))
        self.order.setToolTip(self.tr("出战顺序"))
        self.button.retranslateUi()
        self.box.check_box.setText(self._title(self.team_number))
        # 编队号最多两位；一位数的行也按两位数留宽，各行勾选框一样宽，右边的输入框才对得齐。
        # 最小宽设在外层：勾选框自己的最小宽会在重新套用 QSS 时被 min-width 盖掉。
        # 量文字用 TextShowMnemonic，和 QCheckBox.sizeHint 一样，否则差 1px 的取整
        metrics = self.box.check_box.fontMetrics()
        two_digits, current = (
            metrics.size(Qt.TextFlag.TextShowMnemonic, text).width()
            for text in (self._title(10), self.box.check_box.text())
        )
        self.box.setMinimumWidth(self.box.sizeHint().width() + max(0, two_digits - current))

    def _title(self, team_number: int) -> str:
        return self.tr("编队{0}").format(team_number)

    def retranslateTempUi(self, message_box: MessageBoxEdit):
        message_box.retranslateUi()


class SinnerSelect(QFrame):
    def __init__(
        self,
        config_name,
        label_title,
        parent=None,
    ):
        super().__init__(parent)
        img_path = f"./assets/app/sinner/{config_name}"
        ui_img_path = "./assets/app/sinner/ui_components"
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 0, 0, 0)
        self.setObjectName(config_name)
        # Disable clipping so banner/overlays can extend beyond widget bounds
        self.setAttribute(Qt.WA_TransparentForMouseEvents, False)
        # Initial Style
        self.setStyleSheet(
            """
            QFrame{
                border-radius: 16px;
            }
        """
        )
        # Image Label
        self.label_pic = QFrame(self)
        self.label_pic.setStyleSheet(
            f"""
            QFrame {{
                border-image: url({img_path}/Sinner.png) 0 0 0 0 stretch stretch;
            }}"""
        )

        # Internal CheckBox
        self.box = BaseCheckBox(config_name, None, "", parent=self)
        self.box.setVisible(False)
        self.box.check_box.toggled.connect(self._on_internal_toggle)

        # Number Label
        self.number_label = QLabel(self)
        self.number_label.setAlignment(Qt.AlignCenter)
        self.number_label.setAttribute(Qt.WA_TransparentForMouseEvents)

        font = self.number_label.font()
        font.setPointSize(30)
        font.setBold(True)
        self.number_label.setFont(font)
        self.number_label.setStyleSheet(
            """
            color: rgb(255, 185, 0);
            """
        )  # Amber number color with glow

        # Initialize persistent glow effect
        self.number_glow_effect = QGraphicsDropShadowEffect()
        self.number_glow_effect.setBlurRadius(20)
        self.number_glow_effect.setOffset(0, 0)
        self.number_label.setGraphicsEffect(self.number_glow_effect)

        # SELECTED/BACKUP Banner
        self.banner_label = QLabel(self)
        self.banner_label.setScaledContents(True)  # Auto-scale to label geometry
        self.banner_label.setAttribute(Qt.WA_TransparentForMouseEvents)

        # Frame Overlay
        self.frame_overlay = QLabel(self)
        self.frame_overlay.setAttribute(Qt.WA_TransparentForMouseEvents)
        frame_pixmap = QPixmap(f"{ui_img_path}/FrameOverlay.png")
        self.frame_overlay.setPixmap(frame_pixmap)
        self.frame_overlay.setScaledContents(True)

        # Hover Overlay
        self.hover_overlay = QLabel(self)
        self.hover_overlay.setAttribute(Qt.WA_TransparentForMouseEvents)
        hover_pixmap = QPixmap(f"{ui_img_path}/HoverOverlay.png")
        self.hover_overlay.setPixmap(hover_pixmap)
        self.hover_overlay.setScaledContents(True)

        # Name Label
        self.name_label = QLabel(label_title)
        self.name_label.setAttribute(Qt.WA_TransparentForMouseEvents)

        self.main_layout.addWidget(self.name_label)
        self.main_layout.setAlignment(self.name_label, Qt.AlignBottom | Qt.AlignRight)
        # Load chinese font
        family = font_manager.load_font("./assets/app/fonts/ChineseFont.ttf")
        name_font = QFont(family, 16)
        self.name_label.setFont(name_font)
        self.name_label.setStyleSheet(
            """
            color: rgb(251, 197, 0);
            padding-right: 8px;
            padding-bottom: 12px;
            """
        )

        # sinner card size in game: 537 x 827
        self.setFixedHeight(239)
        self.setFixedWidth(155)

        # 遮罩层
        self.mask_widget = QFrame(self)
        self.mask_widget.setStyleSheet(
            """
            QFrame[checked="true"] {
                background-color: rgba(28, 28, 28, 0.4); /* 半透明深色遮罩 */
                border-radius: 12px;
            }
        """
        )

        self._update_style(self.box.check_box.isChecked())

        # 调整层级顺序，确保覆盖关系正确
        self.label_pic.lower()
        self.number_label.raise_()
        self.banner_label.raise_()
        self.mask_widget.stackUnder(self.number_label)

        self.frame_overlay.stackUnder(self.hover_overlay)
        self.name_label.stackUnder(self.mask_widget)
        self.hover_overlay.lower()

        self.__init__animation__()

    def __init__animation__(self):
        self.ani = QPropertyAnimation(self, b"geometry")
        self.ani_time = 100  # ms
        self.ani.setDuration(self.ani_time)
        self.ani.setEasingCurve(QEasingCurve.InOutQuad)
        self.zoom_factor = 1.1  # 原地放大倍率
        self.raw_geom = None
        self._end_geom = None

    @property
    def end_geom(self):
        """原地放大后的几何位置"""
        if self._end_geom:
            return self._end_geom
        if not self.raw_geom:
            return self.geometry()
        new_width = self.raw_geom.width() * self.zoom_factor
        new_height = self.raw_geom.height() * self.zoom_factor
        new_x = self.raw_geom.x() - (new_width - self.raw_geom.width()) / 2
        new_y = self.raw_geom.y() - (new_height - self.raw_geom.height()) / 2

        self._end_geom = QRect(int(new_x), int(new_y), int(new_width), int(new_height))
        self.setMaximumSize(int(new_width), int(new_height))
        return self._end_geom

    @end_geom.setter
    def end_geom(self, value):
        self._end_geom = value

    def _on_internal_toggle(self, checked):
        self._update_style(checked)

    def _update_style(self, checked):
        if checked:
            self.mask_widget.setProperty("checked", "true")
        else:
            self.mask_widget.setProperty("checked", "false")
        self.mask_widget.style().unpolish(self.mask_widget)
        self.mask_widget.style().polish(self.mask_widget)
        self.update()

    def set_text(self, text):
        self.number_label.setText(text)
        if text and text != "0":
            # Determine banner image and number color based on deployment order
            try:
                number = int(text)
                if number >= 8:
                    # BACKUP: Teal style
                    banner_pixmap = QPixmap("./assets/app/sinner/ui_components/SinnerBackup.png")
                    self.number_label.setStyleSheet(
                        """
                        color: rgb(34, 255, 227);
                        """
                    )
                    # Teal Glow
                    self.number_glow_effect.setColor(QColor(7, 104, 92))
                else:
                    # SELECTED: Amber style
                    banner_pixmap = QPixmap("./assets/app/sinner/ui_components/SinnerSelected.png")
                    self.number_label.setStyleSheet(
                        """
                        color: rgb(255, 185, 0);
                        """
                    )
                    # Amber Glow
                    self.number_glow_effect.setColor(QColor(254, 95, 0))
                self.banner_label.setPixmap(banner_pixmap)
            except ValueError:
                # Fallback if text is not a number
                banner_pixmap = QPixmap("./assets/app/sinner/ui_components/SinnerSelected.png")
                self.banner_label.setPixmap(banner_pixmap)
                # Fallback Glow
                self.number_glow_effect.setColor(QColor(254, 95, 0))

            self.number_label.raise_()
            self.banner_label.raise_()
        else:
            self.number_label.lower()
            self.banner_label.lower()

    def set_checkbox(self, checked):
        self.box.set_checked(checked)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.hover_overlay.lower()
            self.box.check_box.toggle()
            self.ani.stop()
            self.ani.setStartValue(self.geometry())
            self.ani.setEndValue(self.raw_geom)
            self.ani.start()

    def resizeEvent(self, event):
        """
        Resize event: Manually position sub-widgets.
        """
        # Resize background image to full size
        self.label_pic.setGeometry(self.rect())
        self.mask_widget.setGeometry(self.rect())
        # Position frame and hover overlays at 110% size (5% offset on each side)
        margin = int(self.width() * 0.05)
        overlay_rect = self.rect().adjusted(-margin, -margin, margin, margin)
        self.frame_overlay.setGeometry(overlay_rect)
        self.hover_overlay.setGeometry(overlay_rect)
        # Position number at 20% from top with 30% height (Expanded slightly for glow effect)
        number_y = int(self.height() * 0.20)
        number_height = int(self.height() * 0.30)
        self.number_label.setGeometry(0, number_y, self.width(), number_height)
        # Position banner at 50% from top, full widget width, height based on aspect ratio
        # Original banner image is 138x42, aspect ratio = 42/138 ≈ 0.304
        banner_width = int(self.width() * 1.15)  # 115% width for larger banner
        banner_height = int(banner_width * 42 / 138)  # Maintain aspect ratio
        banner_x = int((self.width() - banner_width) / 2)  # Center the banner
        banner_y = int(self.height() * 0.50)
        self.banner_label.setGeometry(banner_x, banner_y, banner_width, banner_height)
        super().resizeEvent(event)

    def enterEvent(self, event):
        """
        Mouse enter event: Show hover overlay and adjust layering.
        Ensures that critical info (number, name) remains visible above the overlay.
        """
        self.hover_overlay.stackUnder(self.mask_widget)
        super().enterEvent(event)
        if self.raw_geom is None:
            self.raw_geom = self.geometry()
        self.ani.stop()
        self.ani.setStartValue(self.raw_geom)
        self.ani.setEndValue(self.end_geom)
        self.ani.start()

    def leaveEvent(self, event):
        """
        Mouse leave event: Hide hover overlay.
        """
        self.hover_overlay.lower()
        super().leaveEvent(event)
        self.ani.stop()
        self.ani.setStartValue(self.geometry())
        self.ani.setEndValue(self.raw_geom)
        self.ani.start()


class ComboBoxSettingCard(SettingCard):
    valueChanged = Signal()

    def __init__(
        self,
        config_name: str,
        icon: Union[str, QIcon, FluentIconBase],
        title,
        content=None,
        texts=None,
        parent=None,
    ):
        super().__init__(icon, title, content, parent)
        self.config_name = config_name

        self.title = title
        self.content = content
        self.texts = texts
        self.setContent(content or "")
        # 说明文字里的提醒色跟着主题换
        qconfig.themeChanged.connect(self.retranslateUi)

        self.comboBox = ComboBox(self)
        self.hBoxLayout.addWidget(self.comboBox, 0, Qt.AlignRight)
        self.hBoxLayout.addSpacing(Spacing.L)

        for key, value in texts.items():
            self.comboBox.addItem(key, userData=value)
            if value == cfg.get_value(config_name):
                self.comboBox.setCurrentText(key)

        self.comboBox.currentIndexChanged.connect(self._onCurrentIndexChanged)
        self.comboBox.currentIndexChanged.connect(self.valueChanged)

    def _onCurrentIndexChanged(self, index: int):
        cfg.set_value(self.config_name, self.comboBox.itemData(index))
        if self.config_name == "language_in_program":
            LanguageManager().set_language(self.comboBox.itemData(index))

    def setContent(self, content: str):
        super().setContent(attention_markup(content))

    def retranslateUi(self):
        self.setTitle(self.tr(self.title))
        self.setContent(self.tr(self.content))
        if self.texts:
            index = 0
            for key in self.texts:
                self.comboBox.setItemText(index, self.tr(key))
                index += 1


class BaseSettingCardGroup(SettingCardGroup):
    def __init__(self, title: str, parent=None):
        super().__init__(title, parent)
        self.text = title

    def retranslateUi(self):
        self.titleLabel.setText(self.tr(self.text))


class BasePushSettingCard(PushSettingCard):
    def __init__(self, text, icon: str | QIcon | FluentIconBase, title, content=None, parent=None, running_text=None):
        super().__init__(text, icon, title, content, parent)
        self.text = text
        self.title = title
        self.content = content
        self.idle_text = text
        self.running_text = running_text
        self.is_running = False
        self._keep_button_width()

    def add_value_box(self, value: str, max_width: int) -> LineEdit:
        """按钮左边放一个只读值框；LineEdit 固定 33px，按钮高度随字体变化，两者要对齐"""
        box = LineEdit()
        box.setAlignment(Qt.AlignCenter)
        box.setReadOnly(True)
        box.setMaximumWidth(max_width)
        box.setFixedHeight(self.button.sizeHint().height())
        box.setText(value)
        index = self.hBoxLayout.count() - 2
        self.hBoxLayout.insertWidget(index, box)
        self.hBoxLayout.insertSpacing(index + 1, Spacing.S)
        return box

    def update_button(self, is_running: bool):
        self.is_running = is_running
        self._show_state(is_running)

    def _show_state(self, is_running: bool):
        # primaryButton 是 qfluentwidgets setting_card.qss 里 PrimaryPushSettingCard 按钮的样式
        self.text = self.running_text if is_running else self.idle_text
        self.button.setObjectName("primaryButton" if is_running else "")
        self.button.setText(self.tr(self.text))
        self.button.style().unpolish(self.button)
        self.button.style().polish(self.button)
        self.button.update()

    def _keep_button_width(self):
        # primaryButton 左右 padding 12px，普通按钮 36px，两种状态的文字也不一样长；
        # 按较宽的那种定最小宽，切换状态时按钮宽度不变
        if self.running_text is None:
            return
        self.button.setMinimumWidth(0)
        widths = []
        for is_running in (True, False):
            self._show_state(is_running)
            widths.append(self.button.sizeHint().width())
        self._show_state(self.is_running)
        self.button.setMinimumWidth(max(widths))

    def retranslateUi(self):
        self.titleLabel.setText(self.tr(self.title))
        self.contentLabel.setText(self.tr(self.content))
        self.button.setText(self.tr(self.text))
        self._keep_button_width()


class BasePrimaryPushSettingCard(PrimaryPushSettingCard):
    def __init__(self, text, icon, title, content=None, parent=None):
        super().__init__(text, icon, title, content, parent)
        self.text = text
        self.title = title
        self.content = content

    def retranslateUi(self):
        self.titleLabel.setText(self.tr(self.title))
        self.contentLabel.setText(self.tr(self.content))
        self.button.setText(self.tr(self.text))


class PushSettingCardMirrorchyan(SettingCard):
    def __init__(
        self,
        text,
        icon: Union[str, QIcon, FluentIconBase],
        title,
        update_callback,
        config_name,
        parent: QObject | None = None,
    ):
        self.config_value = decrypt_string(str(cfg.get_value(config_name)))
        self.update_callback = update_callback
        super().__init__(icon, title, "", parent)

        self.title = title
        self.button_text = text
        self.config_name = config_name

        self.button2 = PrimaryPushButton("获取 CDK", self)
        self.hBoxLayout.addWidget(self.button2, 0, Qt.AlignRight)
        self.hBoxLayout.addSpacing(Spacing.S)
        self.button2.clicked.connect(self.__onclicked2)

        self.button = PushButton(text, self)
        self.hBoxLayout.addWidget(self.button, 0, Qt.AlignRight)
        self.hBoxLayout.addSpacing(Spacing.L)
        self.button.clicked.connect(self.__onclicked)

    def __onclicked(self):
        """保存 Mirror 酱 CDK，并立即触发一次更新检查刷新结果。"""
        message_box = MessageBoxEdit(self.tr(self.title), self.config_value, self.window())
        if message_box.exec():
            # 先写回新的 CDK 配置，再主动触发更新检查，便于立即验证下载源状态。
            base64_cdk = encrypt_string(message_box.getText())
            cfg.set_value(self.config_name, base64_cdk)
            self.contentLabel.setText(message_box.getText())
            self.config_value = message_box.getText()
            parent = self._find_parent(self)
            check_update(parent, flag=True)

    def __onclicked2(self):
        QDesktopServices.openUrl(QUrl("https://mirrorchyan.com/?source=aalc_app"))

    def _find_parent(self, widget):
        while widget.parent() is not None:
            widget = widget.parent()
        return widget

    def retranslateUi(self):
        self.button2.setText(self.tr("获取 CDK"))
        self.titleLabel.setText(self.tr(self.title))
        self.button.setText(self.tr(self.button_text))


class SwitchSettingCard(SettingCard):
    """Setting card with switch button"""

    checkedChanged = Signal(bool)

    def __init__(
        self,
        icon: Union[str, QIcon, FluentIconBase],
        title,
        content=None,
        config_name: str = None,
        parent=None,
    ):
        super().__init__(icon, title, content, parent)
        self.config_name = config_name
        self.switchButton = SwitchButton(self.tr("关"), self, IndicatorPosition.RIGHT)

        self.setValue(cfg.get_value(self.config_name, False))

        self.title = title
        self.content = content
        self.setContent(content or "")
        # 说明文字里的提醒色跟着主题换
        qconfig.themeChanged.connect(self.retranslateUi)

        # add switch button to layout
        self.hBoxLayout.addWidget(self.switchButton, 0, Qt.AlignRight)
        self.hBoxLayout.addSpacing(Spacing.L)

        self.switchButton.checkedChanged.connect(self.__onCheckedChanged)

    def __onCheckedChanged(self, isChecked: bool):
        """switch button checked state changed slot"""
        self.setValue(isChecked)
        cfg.set_value(self.config_name, isChecked)

    def setValue(self, isChecked: bool):
        self.switchButton.setChecked(isChecked)
        self.switchButton.setText(self.tr("开") if isChecked else self.tr("关"))

    def setContent(self, content: str):
        super().setContent(attention_markup(content))

    def retranslateUi(self):
        self.switchButton.setText(self.tr("开") if self.switchButton.checked else self.tr("关"))
        self.titleLabel.setText(self.tr(self.title))
        self.setContent(self.tr(self.content))


class PushSettingCardDate(BasePushSettingCard):
    # clicked = pyqtSignal()
    def __init__(
        self,
        text,
        icon: Union[str, QIcon, FluentIconBase],
        title,
        config_name,
        parent=None,
    ):
        self.config_name = config_name
        self.config_value = datetime.datetime.fromtimestamp(cfg.get_value(config_name))
        super().__init__(text, icon, title, self.config_value.strftime("%Y-%m-%d %H:%M"), parent)
        self.button.clicked.connect(self.__onclicked)

    def __onclicked(self):
        message_box = MessageBoxDate(self.tr(self.title), self.config_value, self.window())
        if message_box.exec():
            self.config_value = message_box.getDateTime()
            cfg.set_value(self.config_name, self.config_value.timestamp())
            self.contentLabel.setText(self.config_value.strftime("%Y-%m-%d %H:%M"))


class PushSettingCardChance(BasePushSettingCard):
    def __init__(
        self,
        text,
        icon: Union[str, QIcon, FluentIconBase],
        title,
        config_name: str,
        max_value=3,
        content=None,
        on_confirm: Callable[[int], None] | None = None,
        parent=None,
        min_value=0,
    ):
        super().__init__(text, icon, title, content, parent)
        self.config_name = config_name
        self.min_value = min_value
        self.max_value = max_value
        self.on_confirm = on_confirm
        self.line_text = self.add_value_box(str(cfg.get_value(self.config_name)), 100)
        self.button.clicked.connect(self.__onclicked)

    def __onclicked(self):
        message_box = MessageBoxSpinbox(
            self.tr(self.title),
            config_name=self.config_name,
            parent=self.window(),
            min_value=self.min_value,
            max_value=self.max_value,
        )
        if message_box.exec():
            new_value = int(message_box.getValue())
            cfg.set_value(f"{self.config_name}", new_value)
            self.line_text.setText(str(new_value))
            if self.on_confirm:
                self.on_confirm(new_value)


class PushSettingCardText(BasePushSettingCard):
    def __init__(
        self,
        text,
        icon: Union[str, QIcon, FluentIconBase],
        title,
        config_name: str,
        content=None,
        validator: Callable[[str], str] | None = None,
        parent=None,
    ):
        super().__init__(text, icon, title, content, parent)
        self.config_name = config_name
        self.validator = validator
        self.line_text = self.add_value_box(str(cfg.get_value(self.config_name)), 180)
        self.button.clicked.connect(self.__onclicked)

    def __onclicked(self):
        current_value = str(cfg.get_value(self.config_name, ""))
        message_box = MessageBoxEdit(self.tr(self.title), current_value, self.window())
        if not message_box.exec():
            return

        new_value = message_box.getText().strip()
        try:
            if self.validator is not None:
                new_value = self.validator(new_value)
        except ValueError as exc:
            MessageBox(self.tr("配置无效"), str(exc), self.window()).exec()
            return

        cfg.set_value(self.config_name, new_value)
        self.line_text.setText(new_value)


class AutoDailyView(FlyoutViewBase):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.config_name = None

        self.vBoxLayout = QVBoxLayout(self)
        self.line_1_box = QWidget(self)
        self.line_1 = QHBoxLayout(self.line_1_box)
        self.label_text = QT_TRANSLATE_NOOP("AutoDailyView", "选择执行的行动")
        self.label = BodyLabel(self.label_text)
        self.task_name = [
            "autodaily_daily",
            "autodaily_get_reward",
            "autodaily_buy_enkephalin",
            "autodaily_mirror",
        ]
        self.box_daily = BaseCheckBox("autodaily_daily", None, QT_TRANSLATE_NOOP("BaseCheckBox", "自动执行日常"))
        self.box_get_reward = BaseCheckBox(
            "autodaily_get_reward",
            None,
            QT_TRANSLATE_NOOP("BaseCheckBox", "自动获取奖励"),
        )
        self.box_buy_enkephalin = BaseCheckBox(
            "autodaily_buy_enkephalin",
            None,
            QT_TRANSLATE_NOOP("BaseCheckBox", "自动狂气换体"),
        )
        self.box_mirror = BaseCheckBox("autodaily_mirror", None, QT_TRANSLATE_NOOP("BaseCheckBox", "自动镜牢"))
        self.line_1.addWidget(self.box_daily)
        self.line_1.addWidget(self.box_get_reward)
        self.line_1.addWidget(self.box_buy_enkephalin)
        self.line_1.addWidget(self.box_mirror)

        self.label2_text = QT_TRANSLATE_NOOP("AutoDailyView", "运行结束后")
        self.label2 = BodyLabel(self.label2_text)
        self.line_2_box = QWidget(self)
        self.line_2 = QHBoxLayout(self.line_2_box)
        self.exit_task_name = [
            "autodaily_exit_game",
            "autodaily_exit_aalc",
            "autodaily_sleep",
            "autodaily_hibernate",
            "autodaily_shutdown",
            "autodaily_lock",
            "autodaily_exit_emulator",
        ]
        self.box_exit_game = BaseCheckBox("autodaily_exit_game", None, QT_TRANSLATE_NOOP("BaseCheckBox", "退出游戏"))
        self.box_exit_emulator = BaseCheckBox(
            "autodaily_exit_emulator", None, QT_TRANSLATE_NOOP("BaseCheckBox", "退出模拟器")
        )
        self.box_exit_aalc = BaseCheckBox("autodaily_exit_aalc", None, QT_TRANSLATE_NOOP("BaseCheckBox", "退出AALC"))
        self.box_sleep = BaseCheckBox("autodaily_sleep", None, QT_TRANSLATE_NOOP("BaseCheckBox", "睡眠"))
        self.box_hibernate = BaseCheckBox("autodaily_hibernate", None, QT_TRANSLATE_NOOP("BaseCheckBox", "休眠"))
        self.box_shutdown = BaseCheckBox("autodaily_shutdown", None, QT_TRANSLATE_NOOP("BaseCheckBox", "关机"))
        self.box_lock = BaseCheckBox("autodaily_lock", None, QT_TRANSLATE_NOOP("BaseCheckBox", "锁屏"))
        self.line_2.addWidget(self.box_exit_game)
        self.line_2.addWidget(self.box_exit_emulator)
        self.line_2.addWidget(self.box_exit_aalc)
        self.line_2.addWidget(self.box_sleep)
        self.line_2.addWidget(self.box_hibernate)
        self.line_2.addWidget(self.box_shutdown)
        self.line_2.addWidget(self.box_lock)

        self.line_3_box = QWidget(self)
        self.line_3 = QHBoxLayout(self.line_3_box)

        self.save_button_text = QT_TRANSLATE_NOOP("AutoDailyView", "保存")
        self.save_button = PrimaryPushButton(self.save_button_text)

        self.line_3.addWidget(self.save_button)

        self.checkboxes = [self.box_sleep, self.box_hibernate, self.box_shutdown, self.box_lock]
        for cb in self.checkboxes:
            cb.check_box.clicked.connect(self.__on_checkbox_clicked)

        self.vBoxLayout.setSpacing(Spacing.M)
        self.vBoxLayout.setContentsMargins(Spacing.L, Spacing.L, Spacing.L, Spacing.L)
        self.vBoxLayout.addWidget(self.label)
        self.vBoxLayout.addWidget(self.line_1_box)
        self.vBoxLayout.addWidget(self.label2)
        self.vBoxLayout.addWidget(self.line_2_box)
        self.vBoxLayout.addWidget(self.line_3_box)

        self.__get_init()

        mediator.autodaily_setting.connect(self.__autodaily_setting)
        self.save_button.clicked.connect(self.__save)
        self.retranslateUi()

    def __get_init(self):
        while self.config_name is None:
            self.config_name = self.__search_parent_class().config_name
        self.setting = cfg.get_value(self.config_name + "_task")
        self.exit_setting = cfg.get_value(self.config_name + "_task_exit")
        exit_old_len = len(self.exit_setting)
        if exit_old_len < 7:
            self.exit_setting = list(self.exit_setting) + [False] * (7 - exit_old_len)
            if exit_old_len > 0 and self.exit_setting[0]:
                self.exit_setting[6] = True

        task = [
            self.box_daily,
            self.box_get_reward,
            self.box_buy_enkephalin,
            self.box_mirror,
        ]
        for i in range(len(task)):
            task[i].set_checked(self.setting[i])
        exit_task = [
            self.box_exit_game,
            self.box_exit_aalc,
            self.box_sleep,
            self.box_hibernate,
            self.box_shutdown,
            self.box_lock,
            self.box_exit_emulator,
        ]
        for i in range(len(exit_task)):
            exit_task[i].set_checked(self.exit_setting[i])

    def __on_checkbox_clicked(self):
        clicked_cb = self.sender()
        # 如果当前点击的被勾选了，则把其他的都取消勾选
        for cb in self.checkboxes:
            if cb.check_box is not clicked_cb:
                cb.blockSignals(True)
                cb.set_checked(False)
                cb.blockSignals(False)

    def __autodaily_setting(self, config_name: str):
        if config_name in self.task_name:
            index = self.task_name.index(config_name)
            self.setting[index] = not self.setting[index]
        elif config_name in self.exit_task_name:
            index = self.exit_task_name.index(config_name)
            self.exit_setting[index] = not self.exit_setting[index]

    def __save(self):
        if len(self.exit_setting) < 7:
            self.exit_setting = list(self.exit_setting) + [False] * (7 - len(self.exit_setting))
        cfg.set_value(self.config_name + "_task", self.setting)
        cfg.set_value(self.config_name + "_task_exit", self.exit_setting)
        # 关闭弹出窗
        parent_card = self.__search_parent_class("DailySettingCard")
        if parent_card is not None and hasattr(parent_card, "_popup"):
            try:
                parent_card._popup.close()
            except Exception:
                pass

    def __search_parent_class(self, class_name="DailySettingCard"):
        current = self.parentWidget()
        while current is not None:
            # 使用 __class__.__name__ 获取类名字符串进行比对
            if current.__class__.__name__ == class_name:
                return current
            current = current.parentWidget()
        return None

    def retranslateUi(self):
        self.label.setText(self.tr(self.label_text))
        self.label2.setText(self.tr(self.label2_text))
        self.save_button.setText(self.tr(self.save_button_text))
        self.box_daily.retranslateUi()
        self.box_get_reward.retranslateUi()
        self.box_buy_enkephalin.retranslateUi()
        self.box_mirror.retranslateUi()
        self.box_exit_game.retranslateUi()
        self.box_exit_emulator.retranslateUi()
        self.box_exit_aalc.retranslateUi()
        self.box_sleep.retranslateUi()
        self.box_hibernate.retranslateUi()
        self.box_shutdown.retranslateUi()
        self.box_lock.retranslateUi()


class DailySettingCard(SwitchSettingCard):
    def __init__(
        self,
        icon: Union[str, QIcon, FluentIconBase],
        title,
        content=None,
        config_name: str = None,
        parent=None,
    ):
        super().__init__(icon, title, content, config_name, parent)
        self.config_name = config_name
        self.autodaily_timepicker = TimePicker()
        if self.config_name[-1] in ["2", "3", "4"]:
            self.value_name = "autodaily_time" + self.config_name[-1]
        else:
            self.value_name = "autodaily_time"
        self.button_text = QT_TRANSLATE_NOOP("DailySettingCard", "设置任务项")

        autodaily_time = cfg.get_value(self.value_name) or "00:00"
        autodaily_qtime = QTime.fromString(autodaily_time, "HH:mm")
        if not autodaily_qtime.isValid():
            autodaily_qtime = QTime(0, 0)
        self.autodaily_timepicker.setTime(autodaily_qtime)
        self.button = PushButton(self.button_text, self)
        current_count = self.hBoxLayout.count()
        self.hBoxLayout.insertWidget(current_count - 2, self.autodaily_timepicker)
        self.hBoxLayout.insertSpacing(current_count - 1, Spacing.L)
        current_count = self.hBoxLayout.count()
        self.hBoxLayout.insertWidget(current_count - 2, self.button)
        self.hBoxLayout.insertSpacing(current_count - 1, Spacing.L)
        self.autodaily_timepicker.setDisabled(not self.switchButton.isChecked())
        self.autodaily_timepicker.timeChanged.connect(self.__onAutoDailyTimepickerChanged)
        self.button.clicked.connect(self.__show_view)
        self.__connect_signal()
        self.retranslateUi()

    def __show_view(self):
        self._popup = PopupTeachingTip.make(
            target=self.button,
            view=AutoDailyView(self),
            tailPosition=TeachingTipTailPosition.RIGHT,
            duration=-1,
            parent=self,
        )

    def __connect_signal(self):
        self.switchButton.checkedChanged.connect(self.__onAutoDailyCheckboxChanged)
        self.autodaily_timepicker.timeChanged.connect(self.__onAutoDailyTimepickerChanged)

    @staticmethod
    def __autodaily_taskname() -> str:
        return "AALC Daily Task"

    def __onAutoDailyCheckboxChanged(self, isChecked):
        helper = ScheduleHelper()
        task_name = self.__autodaily_taskname()
        if self.config_name[-1] in ["2", "3", "4"]:
            task_name += self.config_name[-1]

        cfg.set_value(self.config_name, isChecked)
        if isChecked:
            self.autodaily_timepicker.setDisabled(False)
            time = self.autodaily_timepicker.getTime()
            helper.register_daily_task(
                task_name,
                f"start --exit {self.config_name}",
                time.hour(),
                time.minute(),
            )
        else:
            self.autodaily_timepicker.setDisabled(True)
            helper.unregister_task(task_name)

    def __onAutoDailyTimepickerChanged(self, time: QTime):
        helper = ScheduleHelper()
        task_name = self.__autodaily_taskname()
        if self.config_name[-1] in ["2", "3", "4"]:
            task_name += self.config_name[-1]

        cfg.set_value(self.value_name, time.toString("HH:mm"))
        helper.unregister_task(task_name)
        helper.register_daily_task(task_name, f"start --exit {self.config_name}", time.hour(), time.minute())

    def retranslateUi(self):
        self.button.setText(self.tr(self.button_text))
        self.titleLabel.setText(self.tr(self.title))
        self.contentLabel.setText(self.tr(self.content))


class HotkeySettingCard(BasePushSettingCard):
    def __init__(
        self,
        text,
        icon: str | QIcon | FluentIconBase,
        title,
        hotkeys: dict[str, str],
        parent=None,
    ):
        super().__init__(text, icon, title, "", parent)
        self.button.clicked.connect(self.__on_clicked)
        self.hotkeys = hotkeys

    def __on_clicked(self):
        message_box = HotkeyEditCard(self.tr(self.title), self.hotkeys, self.window())
        message_box.exec()

    def retranslateUi(self):
        super().retranslateUi()
        new_keys = {}
        for key in self.hotkeys:
            tr_key = self.tr(key)
            new_keys[tr_key] = self.hotkeys[key]
        self.hotkeys = new_keys


class KeyButton(PrimaryPushButton):
    def __init__(self, key_name: str, parent=None):
        super().__init__(parent=parent)
        self.key_name = key_name
        self.setText(key_name)
        self.setFocusPolicy(Qt.NoFocus)

    def mousePressEvent(self, e):
        e.ignore()
        self.parent().mousePressEvent(e)

    def mouseReleaseEvent(self, e):
        e.ignore()
        self.parent().mouseReleaseEvent(e)


class KeyEditButton(PushButton):
    kill_key_input = Signal()

    def __init__(self, key_config: str, parent=None):
        super().__init__(parent)
        self.key_config = key_config
        self.key_name: str = cfg.get_value(key_config)
        self.hBoxLayout = QHBoxLayout(self)
        self.hBoxLayout.setAlignment(Qt.AlignCenter)
        self._create_key_button()

        self.hBoxLayout.addStretch(1)
        self.editIcon = BodyLabel()
        self.editIcon.setPixmap(FIF.EDIT.icon().pixmap(16, 16))

        self.hBoxLayout.addWidget(self.editIcon)

        self.setFixedHeight(50)
        self.setMinimumWidth(self.calculate_minimum_width())

        self.clicked.connect(self.__on_clicked)

    def calculate_minimum_width(self):
        # 计算所有子控件的大致宽度
        icon_width = self.editIcon.pixmap().size().width()  # 编辑图标宽度
        margins = self.hBoxLayout.contentsMargins()
        margins_width = margins.left() + margins.right()

        # 估算每个按键按钮的宽度（根据文本长度）
        key_widths = 0
        for key in self.key_name.replace("<", "").replace(">", "").split("+"):
            key_widths += len(key) * 8 + 20  # 粗略估算

        return icon_width + key_widths + margins_width + 20  # 额外留些边距

    def _create_key_button(self):
        key_name = self.key_name
        keys = key_name.replace("<", "").replace(">", "").split("+")
        index = 0
        for key in keys:
            key = key.capitalize()
            key_button = KeyButton(key, self)
            self.kill_key_input.connect(key_button.deleteLater)
            self.hBoxLayout.insertWidget(index, key_button)
            index += 1

    def __on_clicked(self):
        input_card = HotketInputCard(self.tr("设置快捷键"), self.key_config, self.window())
        mediator.hotkey_listener_stop_signal.emit()
        if input_card.exec():
            self.key_name = cfg.get_value(self.key_config)
            self.kill_key_input.emit()
            self._create_key_button()
            self.setMinimumWidth(self.calculate_minimum_width())
            mediator.hotkey_listener_start_signal.emit()
        else:
            mediator.hotkey_listener_start_signal.emit()


class KeyItem(QFrame):
    kill_key_item = Signal(object)

    def __init__(self, key_config: str, content: str, parent=None):
        super().__init__(parent)
        self.key_name = key_config
        self.content = content
        self.hBoxLayout = QHBoxLayout(self)
        self.hBoxLayout.setAlignment(Qt.AlignCenter)
        self.hBoxLayout.setContentsMargins(0, 0, 0, 0)

        self.label = BodyLabel(content)
        self.hBoxLayout.addWidget(self.label)
        self.hBoxLayout.addStretch(1)
        self.button = KeyEditButton(key_config, self)
        self.hBoxLayout.addWidget(self.button)


class HotkeyEditCard(MessageBox):
    def __init__(self, title: str, hotkeys: dict[str, str], parent=None):
        super().__init__(title, "", parent)
        self.yesButton.setText(self.tr("返回"))
        self.textLayout.removeWidget(self.contentLabel)
        self.contentLabel.deleteLater()
        self.cancelButton.setParent(None)
        self.cancelButton.deleteLater()

        for key in hotkeys:
            item = KeyItem(hotkeys[key], key, self)
            item.setFixedWidth(420)
            self.textLayout.addWidget(item)


class HotketInputCard(MessageBox):
    kill_key_input = Signal()

    SHIFT_KEYS = {
        "!": "1",
        "@": "2",
        "#": "3",
        "$": "4",
        "%": "5",
        "^": "6",
        "&": "7",
        "*": "8",
        "(": "9",
        ")": "0",
        "_": "-",
        "+": "=",
        "{": "[",
        "}": "]",
        "|": "\\",
        ":": ";",
        '"': "'",
        "<": ",",
        ">": ".",
        "?": "/",
        "~": "`",
    }

    def __init__(self, title: str, key_config: str, parent=None):
        super().__init__(title, "", parent)
        self.key_config = key_config
        self.key_name: str = cfg.get_value(key_config)
        self.yesButton.setText(self.tr("保存"))
        self.resetButton = PushButton(self.tr("重置"))
        self.buttonLayout.insertWidget(1, self.resetButton, 1, Qt.AlignVCenter)
        self.cancelButton.setText(self.tr("取消"))
        self.contentLabel.setText(self.tr("按下键盘以设置快捷键, 部分特殊按键可能无法使用"))

        self.key_widget = QWidget()
        self.textLayout.addStrut(400)
        self.key_widget.setFixedHeight(200)
        self.key_layout = QHBoxLayout(self.key_widget)
        self.key_layout.setAlignment(Qt.AlignCenter)

        self.textLayout.addWidget(self.key_widget)

        self._create_key_display(self.key_name)
        self.yesButton.clicked.connect(self._save_config)
        self.resetButton.clicked.connect(self._reset_config)

    def _reset_config(self):
        default_config = cfg._load_default_config().get(self.key_config, "")
        self.key_name = default_config
        self.fresh_key_display(default_config)

    def _save_config(self):
        cfg.set_value(self.key_config, self.key_name)

    def _create_key_display(self, key_name: str):
        keys = self._parse_key_name(key_name)
        for key in keys:
            try:
                key = key.capitalize()
                key_button = KeyButton(key, self)
                setFont(key_button, FontSize.KEYCAP)
                self.kill_key_input.connect(key_button.hide)
                self.kill_key_input.connect(key_button.deleteLater)
                self.key_layout.addWidget(key_button)
            except Exception as e:
                log.error(f"Error creating key button for '{key}': {e}")

    def _parse_key_name(self, key_name: str) -> list[str]:
        self.key_name = key_name
        keys = key_name.split("+")
        for index, key in enumerate(keys):
            if len(key) > 2:
                keys[index] = key.replace("<", "").replace(">", "")
        return keys

    def fresh_key_display(self, key_name: str):
        if key_name:
            self.kill_key_input.emit()
            self._create_key_display(key_name)

    def _parse_input_key(self, arg__1: QKeyEvent) -> str:
        key = arg__1.key()
        modifiers = arg__1.modifiers()
        key_parts = []

        if modifiers & Qt.ControlModifier:
            key_parts.append("<ctrl>")
        if modifiers & Qt.AltModifier:
            key_parts.append("<alt>")
        if modifiers & Qt.ShiftModifier:
            key_parts.append("<shift>")

        key_name = QKeySequence(key).toString().lower()
        if key_name in self.SHIFT_KEYS:
            key_name = self.SHIFT_KEYS[key_name]
        if key_name and key_name not in [
            "control",
            "alt",
            "shift",
            "meta",
            "del",
            "ins",
            "pgup",
            "pgdown",
            "capslock",
        ]:
            if len(key_name) > 1:
                key_parts.append(f"<{key_name.lower()}>")
            else:
                key_parts.append(key_name.lower())

        key_name = "+".join(key_parts)
        return key_name

    def keyPressEvent(self, arg__1: QKeyEvent) -> None:
        self.fresh_key_display(self._parse_input_key(arg__1))
        arg__1.ignore()


class TextProgressBar(ProgressBar):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setTextVisible(True)
        if parent:
            self.setObjectName(f"{parent.objectName()}::TextProgressBar")
        else:
            self.setObjectName("TextProgressBar")
        self.specialValue = 0
        qconfig.themeChanged.connect(self.update)

    def paintEvent(self, e):
        palette = theme_palette()
        painter = QPainter(self)
        painter.setRenderHints(QPainter.Antialiasing)

        painter.setPen(palette.border)

        r = self.height() / 2
        w = int(self.val / (self.maximum() - self.minimum()) * self.width())

        # 绘制边框
        painter.drawRoundedRect(0, 0, self.width(), self.height(), r + 2, r + 2)

        painter.setPen(Qt.NoPen)

        painter.setBrush(palette.fill_subtle)

        # 绘制背景
        painter.drawRoundedRect(0, 0, self.width(), self.height(), r + 2, r + 2)

        if self.minimum() >= self.maximum():
            return

        # draw bar
        painter.setPen(Qt.NoPen)
        painter.setBrush(self.barColor())

        fill = QPainterPath()
        fill.addRoundedRect(0, 0, w, self.height(), r, r)
        painter.drawPath(fill)
        # 然后绘制文本
        if self.isTextVisible():
            painter.setFont(self.font())

            text = self.text()

            # 文字横跨填充色和底色：分两次画，各自只画在自己那一段，填充段用强调色上的前景色。
            # 两段都按填充的圆角形状裁剪；按直角矩形裁，圆头上下两角外的字会用强调色上的前景色画在底色上，看不清
            painter.save()
            painter.setClipPath(fill)
            painter.setPen(on_accent(self.barColor()))
            painter.drawText(self.rect(), Qt.AlignCenter, text)
            painter.restore()
            track = QPainterPath()
            track.addRect(QRectF(self.rect()))
            painter.setClipPath(track.subtracted(fill))
            painter.setPen(palette.text_primary)
            painter.drawText(self.rect(), Qt.AlignCenter, text)

    def text(self) -> str:
        return (
            self.format()
            .replace("%p", str(self.percentage()))
            .replace("%v", str(self.value()))
            .replace("%m", str(self.maximum()))
            .replace("%raw", str(self.specialValue))
        )

    def percentage(self):
        """计算百分比"""
        if self.maximum() <= self.minimum():
            return 100
        return int((self.value() - self.minimum()) * 100 / (self.maximum() - self.minimum()))


class ObserveGiftSelectionRow(SimpleCardWidget):
    selectionChanged = Signal(int, object)
    removeRequested = Signal(int)

    def __init__(self, row_index: int, system_options: list[tuple[str, str]], labels: dict[str, str], parent=None):
        super().__init__(parent)
        self.row_index = row_index
        self._system_options = system_options
        self._labels = labels

        self.layout_ = QHBoxLayout(self)
        self.layout_.setContentsMargins(Spacing.L, Spacing.XS, Spacing.M, Spacing.XS)
        self.layout_.setSpacing(Spacing.L)
        self.layout_.setAlignment(Qt.AlignLeft)

        self.system_label = BodyLabel()
        self.level_label = BodyLabel()
        self.row_label = BodyLabel()
        self.col_label = BodyLabel()

        self.system_combo = ComboBox(self)
        self.level_combo = ComboBox(self)
        self.row_combo = ComboBox(self)
        self.col_combo = ComboBox(self)
        self.remove_button = PushButton("-", self)
        self.system_group = QWidget(self)
        self.level_group = QWidget(self)
        self.row_group = QWidget(self)
        self.col_group = QWidget(self)

        self.system_label.setFixedWidth(34)
        self.level_label.setFixedWidth(34)
        self.row_label.setFixedWidth(54)
        self.col_label.setFixedWidth(54)

        self.system_combo.setMinimumWidth(120)
        self.level_combo.setFixedWidth(80)
        self.row_combo.setFixedWidth(90)
        self.col_combo.setFixedWidth(90)
        self.remove_button.setToolTip(self.tr("移除或清空当前控件组"))

        self._init_group_layout(self.system_group, self.system_label, self.system_combo)
        self._init_group_layout(self.level_group, self.level_label, self.level_combo)
        self._init_group_layout(self.row_group, self.row_label, self.row_combo)
        self._init_group_layout(self.col_group, self.col_label, self.col_combo)

        for widget in (
            self.system_group,
            self.level_group,
            self.row_group,
            self.col_group,
            self.remove_button,
        ):
            self.layout_.addWidget(widget)

        self._populate_system_combo()
        self._populate_simple_combo(self.level_combo, OBSERVE_LEVEL_VALUES)
        self._populate_simple_combo(self.row_combo, OBSERVE_ROW_VALUES)
        self._populate_simple_combo(self.col_combo, OBSERVE_COL_VALUES)
        self.retranslate_row(labels, system_options)

        self.system_combo.currentIndexChanged.connect(self._emit_selection_changed)
        self.level_combo.currentIndexChanged.connect(self._emit_selection_changed)
        self.row_combo.currentIndexChanged.connect(self._emit_selection_changed)
        self.col_combo.currentIndexChanged.connect(self._emit_selection_changed)
        self.remove_button.clicked.connect(lambda: self.removeRequested.emit(self.row_index))

        self.set_selection(ObserveGiftSelection())

    def _populate_system_combo(self):
        self.system_combo.clear()
        self.system_combo.addItem("-", userData=None)
        for system, label in self._system_options:
            self.system_combo.addItem(label, userData=system)

    def _populate_simple_combo(self, combo: ComboBox, values: tuple[int, ...]):
        combo.clear()
        combo.addItem("-", userData=None)
        for value in values:
            combo.addItem(str(value), userData=value)

    def _init_group_layout(self, group_widget: QWidget, label: QLabel, combo: ComboBox):
        group_layout = QHBoxLayout(group_widget)
        group_layout.setContentsMargins(0, 0, 0, 0)
        group_layout.setSpacing(Spacing.S)
        group_layout.addWidget(label)
        group_layout.addWidget(combo)
        group_layout.setAlignment(Qt.AlignLeft)

    def _set_combo_value(self, combo: ComboBox, value):
        for index in range(combo.count()):
            if combo.itemData(index) == value:
                combo.setCurrentIndex(index)
                return
        combo.setCurrentIndex(0)

    def _emit_selection_changed(self):
        self.selectionChanged.emit(self.row_index, self.get_selection())

    def get_selection(self) -> ObserveGiftSelection:
        return ObserveGiftSelection(
            system=self.system_combo.currentData(),
            level=self.level_combo.currentData(),
            row=self.row_combo.currentData(),
            col=self.col_combo.currentData(),
        )

    def set_selection(self, selection: ObserveGiftSelection):
        for combo in (self.system_combo, self.level_combo, self.row_combo, self.col_combo):
            combo.blockSignals(True)

        self._set_combo_value(self.system_combo, selection.system)
        self._set_combo_value(self.level_combo, selection.level)
        self._set_combo_value(self.row_combo, selection.row)
        self._set_combo_value(self.col_combo, selection.col)

        for combo in (self.system_combo, self.level_combo, self.row_combo, self.col_combo):
            combo.blockSignals(False)

    def retranslate_row(self, labels: dict[str, str], system_options: list[tuple[str, str]]):
        self._labels = labels
        self._system_options = system_options
        self.system_label.setText(labels["system"])
        self.level_label.setText(labels["level"])
        self.row_label.setText(labels["row"])
        self.col_label.setText(labels["col"])
        self.remove_button.setToolTip(self.tr("移除或清空当前控件组"))

        current_selection = self.get_selection()
        self.system_combo.blockSignals(True)
        self._populate_system_combo()
        self.system_combo.blockSignals(False)
        self.set_selection(current_selection)
