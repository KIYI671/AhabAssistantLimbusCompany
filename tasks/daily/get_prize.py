from time import sleep, time

import numpy as np

from module.automation import auto
from module.decorator.decorator import begin_and_finish_time_log
from module.logger import log
from tasks.base.retry import check_times, retry
from utils.path_manager import path_manager

# 徽章区域以 2560×1440 为基准，随截图尺寸缩放。
PASS_DAILY_DOT_ROI = (520, 365, 615, 440)
PASS_WEEKLY_DOT_ROI = (520, 650, 615, 735)
PASS_SEASONAL_DOT_ROI = (520, 935, 615, 1020)
MAIL_DOT_ROI = (2245, 155, 2340, 220)
REWARD_DOT_MIN_AREA = 500
PASS_MISSION_PAGE_HEIGHT = 5 * 174


def reward_red_dot_mask(roi_rgb):
    """提取任务和邮件提示徽章的暗红底色，排除金框、棕色卡面和褪色 CLEAR 印章。"""
    r, g, b = np.moveaxis(roi_rgb.astype(np.int16), -1, 0)
    mask = (r >= 110) & (r - np.maximum(g, b) >= 100) & (g <= 30) & (b <= 30)
    return mask.astype(np.uint8) * 255


def _claim_pass_missions(start_time):
    """领取通行证经验"""
    while True:
        start_time = max(start_time, auto.get_restore_time() or start_time)
        if check_times(start_time):
            log.error("等待通行证任务截图超时")
            return False
        if auto.take_screenshot() is not None:
            break
    positions = auto.find_element("pass/pass_coin.png", find_type="image_with_multiple_targets") or []
    for x, y in sorted(positions, key=lambda position: position[1]):
        auto.mouse_click(x, y)
    return retry() is not False


def _scroll_pass_missions():
    """向上拖动五张卡片的距离，进入赛季第二页。"""
    scale = auto.screenshot.height / 1440
    auto.mouse_swipe_for_scroll(
        round(1000 * scale),
        round(1200 * scale),
        dy=-round(PASS_MISSION_PAGE_HEIGHT * scale),
    )
    sleep(0.5)


@begin_and_finish_time_log(task_name="收取任务及通行证奖励", calculate_time=False)
def get_pass_prize(*, claim_missions=True, claim_rewards=True):
    if not (claim_missions or claim_rewards):
        return True
    auto.model = "clam"
    season_position = auto.get_template_position("home/season_assets.png", "center")
    start_time = time()
    while True:
        start_time = max(start_time, auto.get_restore_time() or start_time)
        if check_times(start_time):
            log.error("无法收取任务奖励：进入任务页面超时")
            return False
        if auto.take_screenshot() is None:
            continue
        if auto.find_element("pass/daily_assets.png") or auto.find_element("pass/daily2_assets.png"):
            break
        if auto.click_element("pass/pass_missions_assets.png"):
            continue
        if auto.find_element("home/mail_assets.png", model="normal"):
            if season_position is None:
                log.error("无法收取任务奖励：赛季入口模板没有有效坐标")
                return False
            auto.mouse_click(*season_position)
            continue
        auto.mouse_to_blank()
    for name, target, alternate, tab_roi in (
        (
            ("Daily", "pass/daily_assets.png", "pass/daily2_assets.png", PASS_DAILY_DOT_ROI),
            ("Weekly", "pass/weekly_assets.png", "pass/weekly2_assets.png", PASS_WEEKLY_DOT_ROI),
            ("Seasonal", "pass/seasonal_assets.png", "pass/seasonal2_assets.png", PASS_SEASONAL_DOT_ROI),
        )
        if claim_missions
        else ()
    ):
        log.info(f"正在领取 {name} 任务奖励")
        start_time = time()
        while True:
            start_time = max(start_time, auto.get_restore_time() or start_time)
            if check_times(start_time):
                log.error(f"无法收取 {name} 任务奖励：领取超时")
                return False
            tab_dots = auto.find_regions_by_color(
                tab_roi, reward_red_dot_mask, min_area=REWARD_DOT_MIN_AREA, min_dist=80
            )
            if tab_dots is None:
                continue
            if not tab_dots:
                break
            if name == "Seasonal":
                if not (auto.click_element("pass/weekly_assets.png") or auto.click_element("pass/weekly2_assets.png")):
                    continue
            if not (auto.click_element(target) or auto.click_element(alternate)):
                continue
            if not _claim_pass_missions(start_time):
                return False
            if name == "Seasonal":
                _scroll_pass_missions()
                if not _claim_pass_missions(start_time):
                    return False

    if not claim_rewards:
        return True

    log.info("正在领取通行证奖励")
    start_time = time()
    while True:
        start_time = max(start_time, auto.get_restore_time() or start_time)
        if check_times(start_time):
            log.error("无法收取通行证奖励：进入奖励页面超时")
            return False
        if auto.take_screenshot() is None:
            continue
        if auto.click_element("pass/battle_pass_assets.png"):
            break
    sleep(0.5)
    if retry() is False:
        return False
    if auto.click_element("pass/claim_all_assets.png"):
        if auto.click_element(
            "mirror/claim_reward/rewards_acquired_assets.png",
            model="normal",
            take_screenshot=True,
            max_retries=5,
            offset=False,
        ):
            return True
        log.error("无法确认领取通行证奖励")
        return False
    log.info("暂无可领取的通行证奖励")
    return True


def _mail_close_position() -> tuple[int, int] | None:
    return auto.find_element("mail/close_assets.png", model="normal", threshold=0.7)


def _close_mailbox() -> bool:
    close_position = _mail_close_position()
    if not close_position and path_manager.current_theme == "dark":
        # 仅在已确认进入邮箱后使用。深色主题按钮反色，但位置与默认主题相同。
        close_position = auto.get_template_position("mail/close_assets.png", "center")
    if not close_position:
        log.error("无法定位邮箱关闭按钮")
        return False
    return auto.mouse_action_with_pos(close_position, offset=False)


@begin_and_finish_time_log(task_name="收取邮件奖励", calculate_time=False)
def get_mail_prize() -> bool:
    auto.model = "clam"
    start_time = time()
    entry_checked = False
    close_seen = False
    while True:
        start_time = max(start_time, auto.get_restore_time() or start_time)
        if check_times(start_time):
            log.error("无法收取邮件奖励：领取超时")
            return False
        if retry() is False:
            return False

        if not entry_checked:
            # 颜色识别后保留同一帧的灰度图，避免跨帧判断红标和邮箱入口。
            mail_dots = auto.find_regions_by_color(
                MAIL_DOT_ROI, reward_red_dot_mask, min_area=REWARD_DOT_MIN_AREA, retry_screenshot=False
            )
            if mail_dots is None:
                continue
            mail_position = auto.find_element("home/mail_assets.png", model="normal")
            mailbox_open = _mail_close_position() or auto.find_element("mail/claim_all_assets.png")
            if not (mail_position or mailbox_open):
                continue
            if not mail_dots:
                log.info("邮箱无红色提示，跳过邮件领取")
                return True
            entry_checked = True
            if not mailbox_open:
                if not auto.mouse_action_with_pos(mail_position, offset=False):
                    return False
                continue

        # 邮箱弹窗下仍可能识别到信封；点击过入口后只处理弹窗，不再点击入口。
        if auto.click_element("mail/claim_all_assets.png"):
            sleep(3)
            if retry() is False:
                return False
            break
        if close_position := _mail_close_position():
            # 加载时关闭按钮可能先出现，连续两帧没有全部领取按钮才退出。
            if not close_seen:
                close_seen = True
                continue
            log.info("邮箱已打开，未识别到全部领取按钮")
            return auto.mouse_action_with_pos(close_position, offset=False)
        close_seen = False
        auto.mouse_to_blank()

    if auto.click_element("mail/get_mail_prize_confirm.png") and retry() is False:
        return False
    return _close_mailbox()
