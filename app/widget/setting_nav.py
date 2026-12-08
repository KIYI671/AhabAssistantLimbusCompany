from PySide6.QtCore import QCoreApplication, QEvent, QPoint, Qt, Signal
from PySide6.QtWidgets import QListWidgetItem, QScrollBar, QVBoxLayout, QWidget
from qfluentwidgets import ListWidget, SimpleCardWidget, getFont

from app.common.theme import FontSize, Spacing

# 点导航时，目标组滚到离 viewport 顶部这么远的位置；手动滚动时组顶进入这个距离就算到了
SECTION_TOP_MARGIN = Spacing.S


def section_at(tops: list[int], value: int, maximum: int, page: int) -> int:
    """滚动条在 value 时应高亮第几组；tops 是各组顶部在内容里的 y，从小到大"""
    # 最后几组的顶部到不了 viewport 顶部，所以离底部不到一屏时，判定线从 viewport 顶部逐渐移到内容底部
    window = min(page, maximum)
    remaining = maximum - value
    extra = page * (1 - remaining / window) if 0 < window and remaining < window else 0
    line = value + extra + SECTION_TOP_MARGIN
    return max((i for i, top in enumerate(tops) if top <= line), default=0)


class SettingNav(SimpleCardWidget):
    """侧边导航栏组件"""

    # 当导航栏按钮被点击时发出信号，传递目标 widget 供右侧滚动区域定位
    navClicked = Signal(str, object)

    def __init__(self, parent=None):
        super().__init__(parent=parent)
        self.setFixedWidth(200)  # ui-size: 导航栏固定宽度

        self.nav_list = ListWidget(self)
        self.nav_list.itemClicked.connect(self.__on_item_clicked)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(Spacing.XS, Spacing.XS, Spacing.XS, Spacing.XS)
        layout.addWidget(self.nav_list)

        self.nav_items = []
        self.nav_rows: dict[str, QListWidgetItem] = {}
        self._current_nav: str | None = None

    def add_nav_items(self, items: list[tuple[str, str, object]]):
        """初始化导航栏组件
        :param items: ordered navigation items: (key, title, widget)
        """
        self.nav_items = items
        for key, title, _widget in self.nav_items:
            item = QListWidgetItem(title)
            # ListWidget 的 delegate 只认每行自己的字体，没设就画 13px，列表的 setFont() 不起作用
            item.setFont(getFont(FontSize.BODY_LARGE))
            item.setData(Qt.ItemDataRole.UserRole, key)
            self.nav_list.addItem(item)
            self.nav_rows[key] = item

        if self.nav_items:
            self.set_active_nav(self.nav_items[0][0], emit_signal=False)
        self.retranslateUi()

    def changeEvent(self, event):
        if event.type() == QEvent.Type.LanguageChange:
            self.retranslateUi()
        super().changeEvent(event)

    def __on_item_clicked(self, item: QListWidgetItem):
        self.set_active_nav(item.data(Qt.ItemDataRole.UserRole), emit_signal=True)

    def set_active_nav(self, key: str, emit_signal: bool = True):
        """设置当前激活的导航栏项目
        :param key: 导航栏项目的标识符
        :param emit_signal: 是否发出 navClicked 通知以便外部滚动
        """
        if key not in self.nav_rows:
            return
        self._current_nav = key
        self.nav_list.setCurrentItem(self.nav_rows[key])

        if emit_signal:
            for k, _title, widget in self.nav_items:
                if k == key:
                    self.navClicked.emit(k, widget)
                    break

    def process_content_scrolled(self, bar: QScrollBar, scroll_widget: QWidget):
        """右侧内容滚动后，高亮当前所在的卡片组"""
        if not self.nav_items:
            return
        tops = [widget.mapTo(scroll_widget, QPoint(0, 0)).y() for _key, _title, widget in self.nav_items]
        key = self.nav_items[section_at(tops, bar.value(), bar.maximum(), bar.pageStep())][0]
        if key != self._current_nav:
            self.set_active_nav(key, emit_signal=False)

    def retranslateUi(self):
        """更新导航栏项目的多语言翻译"""
        for key, title_key, _widget in self.nav_items:
            if key in self.nav_rows:
                self.nav_rows[key].setText(QCoreApplication.translate("Nav", title_key))
