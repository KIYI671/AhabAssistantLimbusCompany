import copy
import re
from collections import deque
from functools import lru_cache

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QVBoxLayout,
    QWidget,
)
from qfluentwidgets import (
    Action,
    BodyLabel,
    DropDownPushButton,
    InfoBarPosition,
    PrimaryPushButton,
    PushButton,
    RoundMenu,
    ScrollArea,
    StrongBodyLabel,
    SubtitleLabel,
    TitleLabel,
    isDarkTheme,
)
from qfluentwidgets import (
    FluentIcon as FIF,
)
from qframelesswindow import FramelessDialog, StandardTitleBar

from app.base_tools import BaseSpinBox
from app.card.messagebox_custom import BaseInfoBar, MessageBoxConfirm, MessageBoxEdit
from app.format_notices import show_unsupported_format_error
from app.language_manager import LanguageManager
from module.config import cfg, theme_list
from module.config.format_version import UnsupportedFormatError
from module.config.theme_pack_import_export import (
    export_theme_pack_weight,
    export_theme_pack_weight_to_base64,
    generate_theme_pack_export_filename,
    import_theme_pack_weight,
    import_theme_pack_weight_from_base64,
)
from module.game_data.names import LocalizedName
from module.game_data.theme_packs import load_theme_pack_names, theme_pack_cover_path, theme_pack_ids_only_in

THEME_PACK_PREVIEW_SIZE = QSize(150, 272)
THEME_PACK_CARD_BATCH_SIZE = 5


@lru_cache(maxsize=128)
def load_theme_pack_preview(image_path: str) -> QPixmap:
    """加载并缓存显示尺寸的主题包预览，避免每次打开都解码原图。"""
    pixmap = QPixmap(image_path)
    if pixmap.isNull():
        return pixmap
    return pixmap.scaled(
        THEME_PACK_PREVIEW_SIZE,
        Qt.AspectRatioMode.KeepAspectRatio,
        Qt.TransformationMode.SmoothTransformation,
    )


class ThemePackImageLabel(QLabel):
    """显示主题包封面，透明区域直接透出卡片底色。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(THEME_PACK_PREVIEW_SIZE)
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setScaledContents(False)
        self.setAutoFillBackground(False)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.setStyleSheet("background: transparent;")


class ThemePackCard(QFrame):
    """单个主题包卡片组件"""

    weight_changed = Signal(int, int)  # theme_id, weight

    def __init__(self, theme_id: int, name: LocalizedName, weight: int, parent=None):
        super().__init__(parent)
        self.theme_id = theme_id
        self.name = name
        self.weight = int(weight)
        self.setObjectName(f"ThemePackCard_{theme_id}")
        self.setFixedSize(200, 395)  # 按设置卡片尺寸

        self.__init_widget()
        self.__init_layout()
        self._apply_styles()

        # 设置初始权重值
        self.weight_spinbox.spin_box.setValue(self.weight)

    def __init_widget(self):
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(10, 10, 10, 10)
        self.main_layout.setSpacing(6)

        # 图片标签允许新版 380x690 RGBA 封面完整显示透明边缘。
        self.image_label = ThemePackImageLabel(self)

        pixmap = load_theme_pack_preview(theme_pack_cover_path(self.theme_id))
        if not pixmap.isNull():
            self.image_label.setPixmap(pixmap)
        else:
            self.image_label.setText(self.tr("无图片"))
            self.image_label.setStyleSheet("background-color: rgba(128, 128, 128, 0.3); border-radius: 5px;")

        # 主题包名称标签，跟随界面语言
        self.name_label = StrongBodyLabel()
        self.name_label.setText(self.name.for_language(cfg.language_in_program))
        self.name_label.setAlignment(Qt.AlignCenter)
        self.name_label.setWordWrap(True)

        # 权重输入框 - 使用 BaseSpinBox
        self.weight_spinbox = BaseSpinBox(None, parent=self, min_value=-10, min_step=1)
        self.weight_spinbox.spin_box.setRange(-10, 10)
        self.weight_spinbox.spin_box.setAlignment(Qt.AlignCenter)
        self.weight_spinbox.spin_box.valueChanged.connect(self._on_weight_changed)

        # 权重标签
        self.weight_label = BodyLabel()
        self.weight_label.setText(self.tr("权重:"))
        self.weight_label.setAlignment(Qt.AlignCenter)

    def __init_layout(self):
        self.main_layout.addWidget(self.image_label, 0, Qt.AlignCenter)
        self.main_layout.addWidget(self.name_label, 0, Qt.AlignCenter)

        # 权重输入区域
        self.weight_layout = QHBoxLayout()
        self.weight_layout.addStretch()
        self.weight_layout.addWidget(self.weight_label)
        self.weight_layout.addWidget(self.weight_spinbox)
        self.weight_layout.addStretch()

        self.main_layout.addLayout(self.weight_layout)

    def _apply_styles(self):
        """根据当前主题设置样式表"""
        if isDarkTheme():
            self.setStyleSheet("""
                ThemePackCard {
                    background-color: rgba(255, 255, 255, 0.05);
                    border: 1px solid rgba(255, 255, 255, 0.15);
                    border-radius: 8px;
                }
                ThemePackCard:hover {
                    background-color: rgba(255, 255, 255, 0.1);
                    border: 1px solid rgba(255, 255, 255, 0.3);
                }
                StrongBodyLabel {
                    color: white;
                    background-color: transparent;
                }
                BodyLabel {
                    color: rgba(255, 255, 255, 0.85);
                    background-color: transparent;
                    border: none;
                }
                BaseSpinBox {
                    background-color: transparent;
                    border: none;
                }
                SpinBox {
                    background-color: rgba(255, 255, 255, 0.08);
                    border: 1px solid rgba(255, 255, 255, 0.2);
                    border-radius: 4px;
                    color: white;
                }
                SpinBox:hover {
                    background-color: rgba(255, 255, 255, 0.12);
                    border: 1px solid rgba(255, 255, 255, 0.3);
                }
            """)
        else:
            self.setStyleSheet("""
                ThemePackCard {
                    background-color: rgba(0, 0, 0, 0.03);
                    border: 1px solid rgba(0, 0, 0, 0.1);
                    border-radius: 8px;
                }
                ThemePackCard:hover {
                    background-color: rgba(0, 0, 0, 0.06);
                    border: 1px solid rgba(0, 0, 0, 0.2);
                }
                StrongBodyLabel {
                    color: black;
                    background-color: transparent;
                }
                BodyLabel {
                    color: rgba(0, 0, 0, 0.85);
                    background-color: transparent;
                    border: none;
                }
                BaseSpinBox {
                    background-color: transparent;
                    border: none;
                }
                SpinBox {
                    background-color: rgba(255, 255, 255, 0.8);
                    border: 1px solid rgba(0, 0, 0, 0.15);
                    border-radius: 4px;
                    color: black;
                }
                SpinBox:hover {
                    background-color: rgba(255, 255, 255, 1);
                    border: 1px solid rgba(0, 0, 0, 0.25);
                }
            """)

    def _on_weight_changed(self, value):
        """权重值改变时触发"""
        self.weight_changed.emit(self.theme_id, value)

    def update_weight(self, weight):
        """更新权重显示值"""
        self.weight_spinbox.spin_box.setValue(int(weight))

    def retranslateUi(self):
        self.weight_label.setText(self.tr("权重:"))
        self.name_label.setText(self.name.for_language(cfg.language_in_program))
        pixmap = self.image_label.pixmap()
        if pixmap is None or pixmap.isNull():
            self.image_label.setText(self.tr("无图片"))

    def cleanup(self):
        """清理资源，断开信号连接"""
        try:
            self.weight_spinbox.spin_box.valueChanged.disconnect(self._on_weight_changed)
        except (RuntimeError, TypeError):
            pass  # 信号可能已经被断开或对象已被销毁


class ThemePackSettingDialog(FramelessDialog):
    """主题包权重设置对话框"""

    def __init__(self, parent, config_data, save_path):
        super().__init__(parent)
        self.setObjectName("ThemePackSettingDialog")
        LanguageManager().register_component(self)
        self.setWindowTitle(self.tr("主题包权重配置"))
        self.setMinimumSize(1100, 600)
        self.resize(1200, 700)

        # 设置自定义标题栏
        self.setTitleBar(StandardTitleBar(self))
        self.titleBar.raise_()
        # 隐藏最小化和最大化按钮
        self.titleBar.minBtn.hide()
        self.titleBar.maxBtn.hide()

        self.theme_pack_names = load_theme_pack_names()
        self.cards: dict[int, ThemePackCard] = {}
        self._pending_cards = deque()
        self._card_load_timer = QTimer(self)
        self._card_load_timer.setSingleShot(True)
        self._card_load_timer.timeout.connect(self._load_theme_pack_batch)

        # 标记是否有未保存的修改
        self._has_unsaved_changes = False

        # 标记是否是保存并关闭
        self._is_save_and_close = False

        # 配置数据和保存路径
        self.config_data = config_data
        self.save_path = save_path
        self.is_team_specific = self.save_path != theme_list.theme_pack_list_path

        # 保存原始配置的副本，用于关闭时不保存恢复
        self._original_config = copy.deepcopy(self.config_data)

        self.__init_widget()
        self.__init_layout()
        self._apply_styles()
        self.load_theme_packs()

    def __init_widget(self):
        # 主滚动区域
        self.scroll_area = ScrollArea(self)
        self.scroll_area.setWidgetResizable(True)
        self.scroll_area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)

        # 滚动内容容器
        self.scroll_widget = QWidget()
        self.scroll_layout = QVBoxLayout(self.scroll_widget)
        self.scroll_layout.setSpacing(20)
        self.scroll_layout.setContentsMargins(20, 20, 20, 20)

        self.scroll_area.setWidget(self.scroll_widget)

        # 标题
        self.title_label = TitleLabel(self.tr("主题包权重配置"), self)
        self.title_label.setAlignment(Qt.AlignCenter)

        # 说明标签
        self.info_label = BodyLabel(
            self.tr(
                "权重说明: 正数=优先选择(值越大优先级越高), 负数=避免选择, 0=无特殊偏好\n"
                "优选阈值说明: 当主题包权重大于或等于优选阈值时，会被优先选中\n"
                "未知卡包权重: 认不出名字的卡包（游戏新增或没读清）使用的权重"
            ),
            self,
        )
        self.info_label.setAlignment(Qt.AlignCenter)

        # 优选阈值设置
        self.threshold_widget = QWidget(self)
        self.threshold_layout = QHBoxLayout(self.threshold_widget)
        self.threshold_layout.setContentsMargins(0, 0, 0, 0)
        self.threshold_layout.setSpacing(8)

        self.threshold_label = BodyLabel(self.tr("优选阈值"), self.threshold_widget)
        self.preferred_threshold_spinbox = BaseSpinBox(None, parent=self.threshold_widget, min_value=-10, min_step=1)
        self.preferred_threshold_spinbox.spin_box.setRange(-10, 10)
        self.preferred_threshold_spinbox.spin_box.setAlignment(Qt.AlignCenter)
        self.preferred_threshold_spinbox.spin_box.setValue(int(self.config_data.get("preferred_thresholds", 0)))
        self.preferred_threshold_spinbox.spin_box.valueChanged.connect(self._on_preferred_threshold_changed)

        self.unknown_weight_label = BodyLabel(self.tr("未知卡包权重"), self.threshold_widget)
        self.unknown_weight_spinbox = BaseSpinBox(None, parent=self.threshold_widget, min_value=-10, min_step=1)
        self.unknown_weight_spinbox.spin_box.setRange(-10, 10)
        self.unknown_weight_spinbox.spin_box.setAlignment(Qt.AlignCenter)
        self.unknown_weight_spinbox.spin_box.setValue(int(self.config_data["unknown_weight"]))
        self.unknown_weight_spinbox.spin_box.valueChanged.connect(self._on_unknown_weight_changed)

        self.threshold_layout.addStretch()
        self.threshold_layout.addWidget(self.threshold_label)
        self.threshold_layout.addWidget(self.preferred_threshold_spinbox)
        self.threshold_layout.addSpacing(24)
        self.threshold_layout.addWidget(self.unknown_weight_label)
        self.threshold_layout.addWidget(self.unknown_weight_spinbox)
        self.threshold_layout.addStretch()

        # 普通模式分组：普通模式会出现的主题包（困难模式也会出现）
        self.normal_group_label = SubtitleLabel(self.tr("普通模式主题包"), self)
        self.normal_grid_widget = QWidget()
        self.normal_grid_layout = QGridLayout(self.normal_grid_widget)
        self.normal_grid_layout.setSpacing(16)
        self.normal_grid_layout.setContentsMargins(0, 0, 0, 0)

        # 困难模式分组：只在困难模式出现的主题包
        self.hard_group_label = SubtitleLabel(self.tr("困难模式主题包"), self)
        self.hard_grid_widget = QWidget()
        self.hard_grid_layout = QGridLayout(self.hard_grid_widget)
        self.hard_grid_layout.setSpacing(16)
        self.hard_grid_layout.setContentsMargins(0, 0, 0, 0)

        # 按钮区域
        self.button_widget = QWidget()
        self.button_widget.setObjectName("button_widget")
        self.button_layout = QHBoxLayout(self.button_widget)
        self.button_layout.setContentsMargins(20, 10, 20, 10)
        self.button_layout.setSpacing(8)

        # 批量操作下拉菜单按钮
        self.batch_menu_button = DropDownPushButton(self.tr("批量操作"), self)
        self.batch_menu_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.batch_menu = RoundMenu(parent=self)

        self.reset_action = Action(FIF.SYNC, self.tr("重置为默认"))
        self.reset_action.triggered.connect(self.reset_to_default)
        self.batch_menu.addAction(self.reset_action)

        self.set_to_global_action = Action(FIF.DOWNLOAD, self.tr("拉取全局配置"))
        self.set_to_global_action.triggered.connect(self.set_to_global)
        self.batch_menu.addAction(self.set_to_global_action)

        self.set_all_negative_action = Action(FIF.REMOVE, self.tr("全部设为 -5"))
        self.set_all_negative_action.triggered.connect(self.set_all_weights_negative)
        self.batch_menu.addAction(self.set_all_negative_action)

        self.batch_menu_button.setMenu(self.batch_menu)

        # 连接以向上显示菜单
        self.batch_menu_button.clicked.connect(lambda: self._show_menu_upward(self.batch_menu_button, self.batch_menu))

        # 导入导出按钮（仅队伍特定配置显示）
        self.export_button = PushButton(FIF.UP, self.tr("导出"))
        self.export_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.export_button.clicked.connect(self.on_export_settings)
        self.export_button.setVisible(self.is_team_specific)

        self.import_button = PushButton(FIF.DOWN, self.tr("导入"))
        self.import_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.import_button.clicked.connect(self.on_import_settings)
        self.import_button.setVisible(self.is_team_specific)

        # 配置码导入导出按钮
        self.copy_code_button = PushButton(FIF.SHARE, self.tr("导出配置码"))
        self.copy_code_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.copy_code_button.clicked.connect(self.on_export_code)
        self.copy_code_button.setVisible(self.is_team_specific)

        self.paste_code_button = PushButton(FIF.EDIT, self.tr("导入配置码"))
        self.paste_code_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.paste_code_button.clicked.connect(self.on_import_code)
        self.paste_code_button.setVisible(self.is_team_specific)

        # 主要操作按钮
        self.save_button = PrimaryPushButton(self.tr("保存并关闭"), self)
        self.save_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.save_button.clicked.connect(self.save_and_close)

        self.close_button = PushButton(self.tr("关闭"), self)
        self.close_button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.close_button.clicked.connect(self.close)

        self.button_layout.addWidget(self.batch_menu_button)
        self.button_layout.addWidget(self.export_button)
        self.button_layout.addWidget(self.import_button)
        self.button_layout.addWidget(self.copy_code_button)
        self.button_layout.addWidget(self.paste_code_button)
        self.button_layout.addStretch()
        self.button_layout.addWidget(self.save_button)
        self.button_layout.addWidget(self.close_button)

    def __init_layout(self):
        # 将组件添加到滚动布局
        self.scroll_layout.addWidget(self.title_label)
        self.scroll_layout.addWidget(self.info_label)
        self.scroll_layout.addWidget(self.threshold_widget)
        self.scroll_layout.addSpacing(10)
        self.scroll_layout.addWidget(self.normal_group_label)
        self.scroll_layout.addWidget(self.normal_grid_widget)
        self.scroll_layout.addSpacing(10)
        self.scroll_layout.addWidget(self.hard_group_label)
        self.scroll_layout.addWidget(self.hard_grid_widget)
        self.scroll_layout.addStretch()
        # 注意：按钮区域不再添加到滚动布局中

        # 主布局 - 上方是滚动区域，下方是固定按钮区域
        self.main_layout = QVBoxLayout(self)
        self.main_layout.setContentsMargins(0, 32, 0, 0)  # 顶部留出 32px 标题栏高度
        self.main_layout.setSpacing(0)
        self.main_layout.addWidget(self.scroll_area, 1)  # 滚动区域占据剩余空间
        self.main_layout.addWidget(self.button_widget)  # 按钮区域固定在底部

    def _apply_styles(self):
        """应用主题样式到各个组件"""
        # 设置对话框自身样式
        if isDarkTheme():
            bg_color = "rgba(28, 28, 28, 1)"
            text_color = "white"
        else:
            bg_color = "white"
            text_color = "black"

        # 设置对话框自身背景色
        self.setStyleSheet(f"""
            ThemePackSettingDialog {{
                background-color: {bg_color};
            }}
            QScrollArea > QWidget {{
                background-color: {bg_color};
            }}
            #button_widget {{
                background-color: {"#2B2B2B" if isDarkTheme() else "#f3f3f3"};
            }}
            TitleLabel {{
                color: {text_color};
                background-color: transparent;
            }}
            SubtitleLabel {{
                color: {text_color};
                background-color: transparent;
                border-bottom: 2px solid {text_color}; padding-bottom: 4px;
            }}
            BodyLabel {{
                color: {text_color};
                background-color: transparent;
            }}
        """)

        # 设置标题栏样式
        self.titleBar.titleLabel.setStyleSheet(
            f"QLabel {{ background: transparent; font-size: 13px; padding: 0 4px; color: {text_color}; }}"
        )
        for btn in [self.titleBar.minBtn, self.titleBar.maxBtn, self.titleBar.closeBtn]:
            btn.setNormalColor(Qt.GlobalColor.white if isDarkTheme() else Qt.GlobalColor.black)
            btn.setHoverColor(Qt.GlobalColor.white if isDarkTheme() else Qt.GlobalColor.black)
            btn.setPressedColor(Qt.GlobalColor.white if isDarkTheme() else Qt.GlobalColor.black)
        self.titleBar.closeBtn.setHoverColor(Qt.GlobalColor.white)

        # 直接设置各内容区域的背景色
        self.scroll_widget.setStyleSheet(f"background-color: {bg_color};")
        self.normal_grid_widget.setStyleSheet(f"background-color: {bg_color};")
        self.hard_grid_widget.setStyleSheet(f"background-color: {bg_color};")

    def load_theme_packs(self):
        """排队加载主题包卡片，让对话框先完成显示。"""
        col_count = 5  # 每行5个卡片
        theme_ids = sorted(self.config_data["theme_pack_weights"])
        hard_only = theme_pack_ids_only_in("hard")
        for grid_layout, group in (
            (self.normal_grid_layout, [theme_id for theme_id in theme_ids if theme_id not in hard_only]),
            (self.hard_grid_layout, [theme_id for theme_id in theme_ids if theme_id in hard_only]),
        ):
            for index, theme_id in enumerate(group):
                weight = self.config_data["theme_pack_weights"][theme_id]
                self._pending_cards.append((theme_id, weight, grid_layout, *divmod(index, col_count)))

        self._set_card_actions_enabled(False)
        self._card_load_timer.start(0)

    def _load_theme_pack_batch(self):
        """每轮创建少量卡片，避免打开对话框前长时间阻塞 UI 线程。"""
        for _ in range(min(THEME_PACK_CARD_BATCH_SIZE, len(self._pending_cards))):
            theme_id, weight, grid_layout, row, col = self._pending_cards.popleft()
            card = ThemePackCard(theme_id, self.theme_pack_names[theme_id], weight)
            card.weight_changed.connect(self._on_weight_changed)
            self.cards[theme_id] = card
            grid_layout.addWidget(card, row, col)

        if self._pending_cards:
            self._card_load_timer.start(0)
        else:
            self._set_card_actions_enabled(True)

    def _set_card_actions_enabled(self, enabled: bool):
        for widget in (
            self.batch_menu_button,
            self.export_button,
            self.import_button,
            self.copy_code_button,
            self.paste_code_button,
            self.save_button,
        ):
            widget.setEnabled(enabled)

    def _on_weight_changed(self, theme_id: int, weight: int):
        """处理权重改变事件，只更新内存中的配置，不保存到文件"""
        self.config_data["theme_pack_weights"][theme_id] = weight
        self._has_unsaved_changes = True

    def _on_unknown_weight_changed(self, value: int):
        self.config_data["unknown_weight"] = int(value)
        self._has_unsaved_changes = True

    def _show_config(self, config: dict):
        """用 config 替换内存中的配置并刷新界面，不保存到文件"""
        self.config_data.clear()
        self.config_data.update(copy.deepcopy(config))
        self.preferred_threshold_spinbox.spin_box.setValue(int(config["preferred_thresholds"]))
        self.unknown_weight_spinbox.spin_box.setValue(int(config["unknown_weight"]))
        for theme_id, card in self.cards.items():
            card.update_weight(config["theme_pack_weights"][theme_id])

    def _show_menu_upward(self, button, menu):
        """在按钮上方而不是下方显示菜单"""
        # 将菜单锚定到按钮的全局左上角，并向上移动菜单高度
        # 使整个菜单显示在按钮上方
        button_pos = button.mapToGlobal(button.rect().topLeft())
        menu_height = menu.sizeHint().height()
        menu.exec(button_pos.__class__(button_pos.x(), button_pos.y() - menu_height))

    def _on_preferred_threshold_changed(self, value: int):
        """处理优选阈值变化，只更新内存中的配置，不保存到文件"""
        self.config_data["preferred_thresholds"] = int(value)
        self._has_unsaved_changes = True

    def reset_to_default(self):
        """重置为默认配置，只更新内存中的配置和界面，不保存到文件"""
        self._show_config(theme_list.default_config)
        self._has_unsaved_changes = True

    def set_to_global(self):
        """将当前配置设置为全局主题包配置（仅内存，不立即保存）。"""
        if not self.is_team_specific:
            return

        global_config = theme_list.load_weights(theme_list.theme_pack_list_path)
        if global_config is None:
            return

        self._show_config(global_config)
        self._has_unsaved_changes = True

    def set_all_weights_negative(self):
        """将当前显示的所有主题包权重批量设置为 -5"""
        for card in self.cards.values():
            card.update_weight(-5)
        self._has_unsaved_changes = True

    def _extract_team_num_from_path(self) -> int:
        """从保存路径中提取队伍编号"""
        match = re.search(r"team_(\d+)", self.save_path)
        if match:
            return int(match.group(1))
        return 0

    def on_export_settings(self):
        """导出主题包权重到 YAML 文件"""
        if not self.is_team_specific:
            return

        team_num = self._extract_team_num_from_path()
        default_filename = generate_theme_pack_export_filename(team_num)

        file_path, _ = QFileDialog.getSaveFileName(
            self, self.tr("导出主题包权重"), default_filename, "YAML Files (*.yaml *.yml)"
        )

        if file_path:
            # 先保存当前配置以确保导出获取最新数据
            theme_list.save_config(path=self.save_path, config_data=self.config_data)

            success = export_theme_pack_weight(team_num, file_path)
            if success:
                BaseInfoBar.success(
                    title=self.tr("导出成功"),
                    content=self.tr("主题包权重已导出到: ") + file_path,
                    orient=Qt.Orientation.Horizontal,
                    isClosable=True,
                    position=InfoBarPosition.TOP,
                    duration=3000,
                    parent=self,
                )
            else:
                BaseInfoBar.error(
                    title=self.tr("导出失败"),
                    content=self.tr("无法导出主题包权重，请检查日志"),
                    orient=Qt.Orientation.Horizontal,
                    isClosable=True,
                    position=InfoBarPosition.TOP,
                    duration=3000,
                    parent=self,
                )

    def on_import_settings(self):
        """从 YAML 文件导入主题包权重"""
        if not self.is_team_specific:
            return

        file_path, _ = QFileDialog.getOpenFileName(self, self.tr("导入主题包权重"), "", "YAML Files (*.yaml *.yml)")

        if not file_path:
            return

        # 显示确认对话框
        confirm = MessageBoxConfirm(
            self.tr("确认导入"), self.tr("导入将覆盖当前主题包权重设置，是否继续？"), self.window()
        )

        if not confirm.exec():
            return

        team_num = self._extract_team_num_from_path()
        try:
            success = import_theme_pack_weight(file_path, team_num)
        except UnsupportedFormatError:
            show_unsupported_format_error(self)
            return

        if success:
            self._show_config(theme_list.load_weights(self.save_path))
            self._has_unsaved_changes = False

            BaseInfoBar.success(
                title=self.tr("导入成功"),
                content=self.tr("主题包权重已导入并应用"),
                orient=Qt.Orientation.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP,
                duration=3000,
                parent=self,
            )
        else:
            BaseInfoBar.error(
                title=self.tr("导入失败"),
                content=self.tr("无法导入主题包权重，请检查文件格式和日志"),
                orient=Qt.Orientation.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP,
                duration=3000,
                parent=self,
            )

    # ---- 配置码导入导出（新增）----
    def on_export_code(self):
        """导出主题包权重为配置码并复制到剪贴板"""
        if not self.is_team_specific:
            return
        theme_list.save_config(path=self.save_path, config_data=self.config_data)
        team_num = self._extract_team_num_from_path()
        code = export_theme_pack_weight_to_base64(team_num)
        if code:
            QApplication.clipboard().setText(code)
            BaseInfoBar.success(
                title=self.tr("导出成功"),
                content=self.tr("配置码已复制到剪贴板"),
                orient=Qt.Orientation.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP,
                duration=3000,
                parent=self,
            )
        else:
            BaseInfoBar.error(
                title=self.tr("导出失败"),
                content=self.tr("无法导出配置码"),
                orient=Qt.Orientation.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP,
                duration=3000,
                parent=self,
            )

    def on_import_code(self):
        """从配置码导入主题包权重"""
        if not self.is_team_specific:
            return
        clipboard_text = QApplication.clipboard().text().strip()
        dialog = MessageBoxEdit(self.tr("导入配置码"), clipboard_text if clipboard_text else "", self)
        if not dialog.exec():
            return
        code = dialog.getText()
        if not code or not code.strip():
            return
        confirm = MessageBoxConfirm(self.tr("确认导入"), self.tr("导入将覆盖当前主题包权重设置"), self.window())
        if not confirm.exec():
            return
        team_num = self._extract_team_num_from_path()
        try:
            success = import_theme_pack_weight_from_base64(code.strip(), team_num)
        except UnsupportedFormatError:
            show_unsupported_format_error(self)
            return
        if success:
            self._show_config(theme_list.load_weights(self.save_path))
            self._has_unsaved_changes = False
            BaseInfoBar.success(
                title=self.tr("导入成功"),
                content=self.tr("主题包权重已导入"),
                orient=Qt.Orientation.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP,
                duration=3000,
                parent=self,
            )
        else:
            BaseInfoBar.error(
                title=self.tr("导入失败"),
                content=self.tr("无法解析配置码"),
                orient=Qt.Orientation.Horizontal,
                isClosable=True,
                position=InfoBarPosition.TOP,
                duration=3000,
                parent=self,
            )

    def save_and_close(self):
        """保存配置到文件并关闭对话框"""
        # save_path 必须提供
        if not self.save_path:
            return
        theme_list.save_config(path=self.save_path, config_data=self.config_data)
        self._has_unsaved_changes = False
        self._is_save_and_close = True  # 标记是保存并关闭
        self.close()

    def retranslateUi(self):
        self.setWindowTitle(self.tr("主题包权重配置"))
        self.title_label.setText(self.tr("主题包权重配置"))
        self.info_label.setText(
            self.tr(
                "权重说明: 正数=优先选择(值越大优先级越高), 负数=避免选择, 0=无特殊偏好\n"
                "优选阈值说明: 当主题包权重大于或等于优选阈值时，会被优先选中\n"
                "未知卡包权重: 认不出名字的卡包（游戏新增或没读清）使用的权重"
            )
        )
        self.threshold_label.setText(self.tr("优选阈值"))
        self.unknown_weight_label.setText(self.tr("未知卡包权重"))
        self.normal_group_label.setText(self.tr("普通模式主题包"))
        self.hard_group_label.setText(self.tr("困难模式主题包"))
        self.batch_menu_button.setText(self.tr("批量操作"))
        self.reset_action.setText(self.tr("重置为默认"))
        self.set_to_global_action.setText(self.tr("拉取全局配置"))
        self.set_all_negative_action.setText(self.tr("全部设为 -5"))
        self.export_button.setText(self.tr("导出"))
        self.import_button.setText(self.tr("导入"))
        self.copy_code_button.setText(self.tr("导出配置码"))
        self.paste_code_button.setText(self.tr("导入配置码"))
        self.save_button.setText(self.tr("保存并关闭"))
        self.close_button.setText(self.tr("关闭"))
        for card in self.cards.values():
            card.retranslateUi()

    def closeEvent(self, event):
        """对话框关闭时注销所有组件，防止内存泄漏

        如果不是保存并关闭且有未保存的修改，
        则恢复到原始配置，不保存到文件。
        """
        if not self._is_save_and_close and self._has_unsaved_changes:
            confirm = MessageBoxConfirm(
                self.tr("存在未保存修改"),
                self.tr("关闭后将丢失未保存的修改，是否继续？"),
                self.window(),
            )
            if not confirm.exec():
                event.ignore()
                return

        # 如果不是保存并关闭，且有未保存的修改，恢复到原始配置
        if not self._is_save_and_close and self._has_unsaved_changes:
            self.config_data.clear()
            self.config_data.update(copy.deepcopy(self._original_config))

        self._card_load_timer.stop()
        self._pending_cards.clear()
        LanguageManager().unregister_component(self)

        # 先断开所有信号连接，防止在清理过程中触发信号
        for card in self.cards.values():
            try:
                card.weight_changed.disconnect(self._on_weight_changed)
            except RuntimeError:
                pass  # 信号可能已经被断开
            # 清理卡片内部资源
            card.cleanup()

        # 清空卡片字典，帮助垃圾回收
        self.cards.clear()

        # 使用 deleteLater 延迟销毁，避免 C++ 对象已删除的问题
        self.deleteLater()

        # 调用父类的 closeEvent
        super().closeEvent(event)
