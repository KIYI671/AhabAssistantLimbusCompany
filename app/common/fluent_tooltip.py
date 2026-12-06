from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import QApplication, QWidget
from qfluentwidgets import ToolTipFilter


class _FluentToolTipInstaller(QObject):
    def eventFilter(self, obj, event):
        if event.type() == QEvent.Type.Enter and isinstance(obj, QWidget) and obj.toolTip() and not _has_own_filter(obj):
            obj.installEventFilter(ToolTipFilter(obj))
        return False


def _has_own_filter(widget: QWidget) -> bool:
    # qfluentwidgets 和本项目都把 ToolTipFilter 的 parent 设成它监听的控件
    return widget.findChild(ToolTipFilter, options=Qt.FindChildOption.FindDirectChildrenOnly) is not None


def install_fluent_tooltips(app: QApplication) -> None:
    """只调了 setToolTip 的控件也显示 qfluentwidgets 的 ToolTip，默认在控件上方，整个程序只装一次"""
    if getattr(app, "_fluent_tooltip_installer", None) is None:
        app._fluent_tooltip_installer = _FluentToolTipInstaller(app)
        app.installEventFilter(app._fluent_tooltip_installer)
