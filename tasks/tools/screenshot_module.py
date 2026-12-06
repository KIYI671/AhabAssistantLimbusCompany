import time

from PySide6.QtCore import QThread, Signal

from module.automation import auto
from module.config import cfg
from module.game_and_screen import screen
from module.logger import log
from module.system.game_control_lock import acquire_game_control_lock, game_lock_path_for_config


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
        should_reset_window = False
        try:
            try:
                from tasks.base.script_task_scheme import init_game

                init_game()
                should_reset_window = cfg.set_windows and cfg.set_reduce_miscontact and not cfg.simulator
            except Exception as e:
                log.error(f"初始化游戏失败: {str(e)}")
                return
            try:
                img = auto.take_screenshot(gray=False)
                if img:
                    timestr = time.strftime("%Y%m%d_%H%M%S", time.localtime())
                    img.save(f"screenshot_{timestr}.png")
                    log.info(f"图片保存为 AALC > screenshot_{timestr}.png")
                    self.on_saved_timestr.emit(timestr)
                else:
                    log.error("截图失败，请确认游戏是否处于启动状态")
            except Exception as e:
                log.error(f"截图错误: {str(e)}")
                return
            finally:
                if should_reset_window:
                    screen.reset_win(activate=False)
        finally:
            lease.release()
