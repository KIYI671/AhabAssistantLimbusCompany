from PySide6.QtCore import QThread, Signal

from tasks.tools.screenshot import capture_game_screenshot


class ScreenshotGet(QThread):
    on_saved_timestr = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.finished.connect(self.deleteLater)

    def run(self):
        timestr = capture_game_screenshot()
        if timestr:
            self.on_saved_timestr.emit(timestr)
