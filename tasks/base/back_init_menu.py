from time import monotonic, sleep

import cv2
import numpy as np

from module.automation import auto
from module.decorator.decorator import begin_and_finish_time_log
from module.logger import log
from tasks.base import update_model_for_retry
from tasks.base.retry import click_title_screen_safely, ensure_simulator_game_started, get_task_stall_timeout, retry
from tasks.mirror.reward_card import get_reward_card
from utils.image_utils import ImageUtils

LOOP_COUNT = 30
EVENT_CLOSE_ROI = (1880, 140, 2480, 500)  # 2560×1440 基准，限定在活动弹窗右上方


def _find_event_close(region: np.ndarray) -> tuple[int, int, float] | None:
    """在已还原到基准分辨率的区域中定位活动关闭键，返回局部中心和相似度。"""
    template = ImageUtils.load_image("home/close_anniversary_event_assets.png", resize=False)
    if template is None:
        return None
    x, y, w, h = cv2.boundingRect(template)
    icon = template[y : y + h, x : x + w]
    if not icon.size or icon.min() == icon.max():
        return None

    # 复用周年活动的叉号。不同活动的按钮尺寸和明暗可能不同，平滑纹理后同时匹配正、负相关。
    blurred = cv2.GaussianBlur(region, (7, 7), 0)
    best = None
    for ratio in (1.0, 0.8, 1.2):
        tw, th = round(w * ratio), round(h * ratio)
        if tw > region.shape[1] or th > region.shape[0]:
            continue
        target = cv2.GaussianBlur(cv2.resize(icon, (tw, th)), (7, 7), 0)
        scores = cv2.matchTemplate(blurred, target, cv2.TM_CCOEFF_NORMED)
        _, score, _, (cx, cy) = cv2.minMaxLoc(np.abs(scores))
        if score < 0.82 or region[cy : cy + th, cx : cx + tw].max() <= 100:
            continue
        if best is None or score > best[2]:
            best = (cx + tw // 2, cy + th // 2, score)
    return best


def close_home_event_popup() -> bool:
    """在当前帧关闭遮挡主页的活动弹窗。点击后调用方需重新截图。"""
    # 归一化匹配在遮罩下仍能命中体力入口，额外检查图标是否变暗。
    box = auto.find_element("home/enkephalin_box_assets.png", threshold=0.75, model="normal")
    if not box:
        return False
    frame = auto.screenshot
    scale = frame.height / 1440
    x, y = box
    radius = round(25 * scale)
    icon = frame.crop((x - radius, y - radius, x + radius, y + radius))
    if icon.getextrema()[1] > 100 or not auto.find_element("home/drive_assets.png", model="normal"):
        return False

    left, top, right, bottom = EVENT_CLOSE_ROI
    crop = tuple(round(v * scale) for v in EVENT_CLOSE_ROI)
    region = np.asarray(frame.crop(crop).resize((right - left, bottom - top)))
    match = _find_event_close(region)
    if match is None:
        return False
    cx, cy, score = match
    position = (round((left + cx) * scale), round((top + cy) * scale))
    log.debug(f"检测到主页活动弹窗，点击关闭键 {position}，相似度 {score:.2f}")
    auto.mouse_action_with_pos(position, offset=False)
    sleep(0.5)
    return True


@begin_and_finish_time_log(task_name="返回主界面")
def back_init_menu(*, allow_restart: bool = True):
    loop_count = LOOP_COUNT
    recovery_started_at = monotonic()
    recovery_timeout = get_task_stall_timeout()
    auto.model = "clam"
    while True:
        # 次数只用于升级识别模式，重启由实际等待时间决定。
        loop_count = max(0, loop_count - 1)
        update_model_for_retry(loop_count, normal_at=20, aggressive_at=10)
        if monotonic() - recovery_started_at >= recovery_timeout:
            if not allow_restart:
                log.warning("无法返回主界面，本次调用禁用内部重启，返回失败")
                return False
            from tasks.base.retry import kill_game, restart_game

            log.error(f"返回主界面等待超过{recovery_timeout}秒，尝试重启游戏")
            kill_game()
            restart_game()
            recovery_started_at = monotonic()
            loop_count = LOOP_COUNT
            auto.model = "clam"
            sleep(1)
            continue
        if ensure_simulator_game_started():
            recovery_started_at = monotonic()
            continue
        if retry() is False:
            return False

        if close_home_event_popup():
            continue
        if auto.click_element("home/window_assets.png"):
            # 切回玻璃窗时签到可能刚弹出，不能用点击前的邮件图标判定成功。
            if auto.take_screenshot() is None or close_home_event_popup():
                continue
            if auto.find_element("home/mail_assets.png", model="normal"):
                return True

        if auto.find_element("base/notification_close_assets.png"):
            from datetime import datetime
            from zoneinfo import ZoneInfo

            from tasks.base.retry import kill_game, restart_game
            from utils.utils import get_day_of_week

            kill_game()
            if get_day_of_week() == 4:
                seoul_tz = ZoneInfo("Asia/Seoul")
                now_time = datetime.now(seoul_tz)
                today_10am = now_time.replace(hour=10, minute=0, second=0, microsecond=0)
                today_12pm = now_time.replace(hour=12, minute=0, second=0, microsecond=0)

                if today_10am <= now_time <= today_12pm:
                    time_remaining = today_12pm - now_time
                    total_seconds = int(time_remaining.total_seconds())
                    msg = f"当前时间为Limbus周常维护时间，距离正常维护时间结束还有{total_seconds}秒，脚本程序将暂停同样时间"
                    log.info(msg)
                    sleep(total_seconds)
            if not allow_restart:
                log.warning("检测到维护提示且本次调用禁用内部重启，返回失败")
                return False
            restart_game()
            recovery_started_at = monotonic()
            loop_count = LOOP_COUNT
            continue

        if auto.click_element("mirror/road_in_mir/towindow&forfeit_confirm_assets.png"):
            continue
        if auto.click_element("mirror/road_in_mir/to_window_assets.png", threshold=0.75):
            continue
        if auto.find_element("mirror/road_in_mir/legend_assets.png"):
            auto.click_element("mirror/road_in_mir/setting_assets.png")
            continue

        if auto.find_element("mirror/road_in_mir/select_encounter_reward_card_assets.png"):
            get_reward_card()

        # 在剧情中
        if auto.click_element("scenes/story_skip_confirm_assets.png"):
            continue
        if auto.click_element("scenes/story_skip_assets.png"):
            continue
        if auto.click_element("scenes/story_meun_assets.png"):
            continue

        # 等待加载情况
        if auto.find_element("base/waiting_assets.png") or auto.find_element("base/waiting_2_assets.png"):
            recovery_started_at = monotonic()
            continue

        # 左上角有后退键
        if auto.click_element("home/back_assets.png") or auto.click_element("home/back2_assets.png"):
            continue

        # 在战斗中
        if auto.click_element("battle/setting_assets.png"):
            sleep(1)
            auto.click_element("battle/give_up_assets.png", take_screenshot=True)
            auto.click_element("battle/normal_give_up_assets.png")
            continue

        # 周年活动弹出的窗口
        if auto.click_element("home/close_anniversary_event_assets.png") or auto.click_element(
            "home/close_anniversary_event2_assets.png"
        ):
            continue

        # 在刚进入游戏界面时
        if auto.find_element("base/clear_all_caches_assets.png", model="clam"):
            if auto.click_element("base/update_confirm_assets.png"):
                recovery_started_at = monotonic()
                continue
            click_title_screen_safely()
            loop_count = LOOP_COUNT
            continue

        if auto.click_element("base/only_option_assets.png", model="clam"):
            continue

        auto.mouse_click_blank()
        auto.key_press("esc")
