import logging
from collections import deque
from threading import Lock

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication

from module.logger.my_log import TranslationFormatter


def translate_logger_message(msg: str) -> str:
    return QApplication.translate("Logger", msg)


class UILogDispatcher(QObject):
    """线程安全的 UI 日志环形缓冲区，保存user日志并通过信号分发给 UI 组件"""

    new_lines = Signal(list)
    cleared = Signal()

    def __init__(self, max_lines: int = 10000):
        super().__init__()
        self.max_lines = max_lines
        self._lock = Lock()
        self._buffer = deque(maxlen=max_lines)

    def snapshot(self) -> list[str]:
        with self._lock:
            return list(self._buffer)

    def append_line(self, line: str) -> None:
        if not line:
            return
        with self._lock:
            self._buffer.append(line)
        self.new_lines.emit([line])

    def clear(self) -> None:
        with self._lock:
            self._buffer.clear()

        self.cleared.emit()


ui_log_dispatcher = UILogDispatcher()


class UILogHandler(logging.Handler):
    """将日志写入 UI 日志缓冲区"""

    def __init__(self, dispatcher: UILogDispatcher):
        super().__init__(level=logging.INFO)
        self.dispatcher = dispatcher

    def emit(self, record):
        try:
            msg = self.format(record)
            self.dispatcher.append_line(msg)
        except Exception:
            self.handleError(record)


def attach_ui_logging(
    logger: logging.Logger | None = None,
    dispatcher: UILogDispatcher | None = None,
) -> UILogHandler:
    target_logger = logger or logging.getLogger("AALC")
    target_dispatcher = dispatcher or ui_log_dispatcher
    for handler in target_logger.handlers:
        if isinstance(handler, UILogHandler) and handler.dispatcher is target_dispatcher:
            return handler

    ui_log_formatter = TranslationFormatter(
        "%(asctime)s - %(message)s",
        "%H:%M:%S",
        no_color=True,
        translator=translate_logger_message,
    )
    ui_log_handler = UILogHandler(target_dispatcher)
    ui_log_handler.setLevel(logging.INFO)
    ui_log_handler.setFormatter(ui_log_formatter)
    target_logger.addHandler(ui_log_handler)
    return ui_log_handler
