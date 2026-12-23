from __future__ import annotations

from time import sleep
from typing import Callable

from module.automation import auto
from module.config import cfg
from module.game_and_screen import screen
from module.logger import log
from tasks.battle.battle import Battle
from utils.path_manager import path_manager


class InfiniteBattleRunner:
    """自动战斗小工具的无头执行器。"""

    def __init__(
        self,
        *,
        defense: bool = False,
        defense_on_turn1: bool = False,
        choice_event_handling: bool = True,
    ):
        self.defense = defense
        self.defense_on_turn1 = defense_on_turn1
        self.choice_event_handling = choice_event_handling
        self.initialized = False
        self.battle = Battle(is_tool=True)
        self.background_click = cfg.background_click

    def stop(self) -> None:
        self.battle.running = False
        if self.background_click is False:
            cfg.set_value("background_click", False)

    def run(
        self,
        *,
        on_initialized: Callable[[], None] | None = None,
        on_error: Callable[[str], None] | None = None,
    ) -> None:
        if not self.initialized:
            try:
                from tasks.base.script_task_scheme import init_game

                init_game()
                self._set_win(on_error)
                path_manager.initialize_paths(reset_eliminations=False)
                auto.clear_img_cache()
                log.debug(f"初始化图片路径: {path_manager.pic_path}")
                self.initialized = True
                if on_initialized is not None:
                    on_initialized()
            except Exception as e:
                if on_error is not None:
                    on_error(f"游戏初始化错误: {str(e)}")
                sleep(2)
                return

        self.battle.fight(
            infinite_battle=True,
            defense_on_turn1=self.defense_on_turn1,
            defense_all_time=self.defense,
            choice_event_handling=self.choice_event_handling,
        )

    def _set_win(self, on_error: Callable[[str], None] | None = None) -> None:
        try:
            if not self.background_click:
                cfg.set_value("background_click", True)
            screen.set_win()
        except Exception as e:
            if on_error is not None:
                on_error(f"窗口设置错误: {str(e)}")
