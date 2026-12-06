from PySide6.QtCore import QCoreApplication, QEvent, QPoint, QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import QListWidgetItem, QVBoxLayout, QWidget
from qfluentwidgets import ListWidget, SimpleCardWidget, getFont

from app.common.theme import FontSize, Spacing


class SettingNav(SimpleCardWidget):
    """侧边导航栏组件"""

    # 当导航栏按钮被点击时发出信号，传递目标 widget 供右侧滚动区域定位
    navClicked = Signal(str, object)

    def __init__(self, parent=None):
        super().__init__(parent=parent)
        self.setFixedWidth(200)

        self.nav_list = ListWidget(self)
        # 方向键只改当前行；点已高亮的行不改当前行，但也要跳回组顶，所以两个信号都要接
        self.nav_list.currentItemChanged.connect(self.__on_item_chosen)
        self.nav_list.itemClicked.connect(self.__on_item_chosen)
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

    def __on_item_chosen(self, item: QListWidgetItem):
        self.set_active_nav(item.data(Qt.ItemDataRole.UserRole), emit_signal=True)

    def set_active_nav(self, key: str, emit_signal: bool = True):
        """设置当前激活的导航栏项目
        :param key: 导航栏项目的标识符
        :param emit_signal: 是否发出 navClicked 通知以便外部滚动
        """
        if key not in self.nav_rows:
            return
        self._current_nav = key
        # 跟随滚动改高亮时不能反过来触发跳转
        with QSignalBlocker(self.nav_list):
            self.nav_list.setCurrentItem(self.nav_rows[key])

        if emit_signal:
            for k, _title, widget in self.nav_items:
                if k == key:
                    self.navClicked.emit(k, widget)
                    break

    def process_content_scrolled(self, value: int, scroll_widget: QWidget):
        """处理右侧内容区域的滚动事件
        根据当前滚动条的位置，计算哪个卡片组最靠近顶部，并自动高亮左侧导航栏的对应项目
        """
        if not self.nav_items:
            return
        closest_key = None
        closest_delta = None
        for key, _title, widget in self.nav_items:
            y = widget.mapTo(scroll_widget, QPoint(0, 0)).y()
            delta = abs(y - value)
            if closest_delta is None or delta < closest_delta:
                closest_delta = delta
                closest_key = key
        if closest_key and closest_key != self._current_nav:
            self.set_active_nav(closest_key, emit_signal=False)

    def retranslateUi(self):
        """更新导航栏项目的多语言翻译"""
        for key, title_key, _widget in self.nav_items:
            if key in self.nav_rows:
                self.nav_rows[key].setText(QCoreApplication.translate("Nav", title_key))
