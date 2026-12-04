from __future__ import annotations

import time

from module.automation import auto
from module.config import cfg
from module.game_and_screen import screen
from module.logger import log


def capture_game_screenshot() -> str | None:
    """初始化游戏画面并截取保存一张 PNG，成功时返回时间戳字符串。"""
    try:
        from tasks.base.script_task_scheme import init_game

        init_game()
        should_reset_window = cfg.set_windows and cfg.set_reduce_miscontact and not cfg.simulator
    except Exception as e:
        log.error(f"初始化游戏失败: {str(e)}")
        return None

    try:
        img = auto.take_screenshot(gray=False)
        if img:
            timestr = time.strftime("%Y%m%d_%H%M%S", time.localtime())
            img.save(f"screenshot_{timestr}.png")
            log.info(f"图片保存为 AALC > screenshot_{timestr}.png")
            return timestr
        log.error("截图失败，请确认游戏是否处于启动状态")
        return None
    except Exception as e:
        log.error(f"截图错误: {str(e)}")
        return None
    finally:
        if should_reset_window:
            screen.reset_win(activate=False)
