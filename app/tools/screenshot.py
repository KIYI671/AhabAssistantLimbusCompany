from PySide6.QtCore import QThread, Signal

from module.config import cfg
from module.logger import log
from module.system.game_control_lock import acquire_game_control_lock, game_lock_path_for_config
from tasks.tools.screenshot import capture_game_screenshot


class ScreenshotGet(QThread):
    on_saved_timestr = Signal(str)
    lock_busy = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._game_lock_path = None
        self.finished.connect(self.deleteLater)

    def run(self):
        lock_path = self._game_lock_path or game_lock_path_for_config(cfg)
        lease = acquire_game_control_lock(lock_path)
        if lease is None:
            log.warning("无法截图：已有任务正在操作游戏")
            self.lock_busy.emit()
            return
        try:
            timestr = capture_game_screenshot()
            if timestr:
                self.on_saved_timestr.emit(timestr)
        finally:
            lease.release()
