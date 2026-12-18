from PySide6.QtCore import QThread, Signal

from module.config import cfg
from module.logger import log
from module.system.game_control_lock import acquire_game_control_lock_for_config
from tasks.tools.screenshot import capture_game_screenshot


class ScreenshotGet(QThread):
    on_saved_timestr = Signal(str)
    lock_busy = Signal()
    lock_error = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._game_lock_path = None
        self.finished.connect(self.deleteLater)

    def run(self):
        try:
            lease = acquire_game_control_lock_for_config(cfg, lock_path=self._game_lock_path)
        except OSError as exc:
            log.error(f"无法截图，访问锁文件失败: {exc}")
            self.lock_error.emit()
            return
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
