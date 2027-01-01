import re
from time import sleep
from typing import Callable

from module.automation import auto
from module.config import cfg
from module.decorator.decorator import begin_and_finish_time_log
from module.logger import log

from .retry import retry
from .task_hooks import get_task_hooks


def get_the_timing(return_time=False):
    if module_position := auto.find_element("enkephalin/lunacy_assets.png", take_screenshot=True):
        my_scale = cfg.set_win_size / 1440
        bbox = (
            module_position[0] - 200 * my_scale,
            module_position[1] + 150 * my_scale,
            module_position[0] + 600 * my_scale,
            module_position[1] + 220 * my_scale,
        )
        ocr_result = auto.find_text_element(None, my_crop=bbox, only_text=True)
        s = ""
        if ocr_result is not None:
            try:
                for ocr in ocr_result:
                    s += str(ocr)
                if ":" in s:
                    parts = s.split(":")
                    minute = int(parts[0][-2:])
                    seconds = int(parts[1][:2])
                    if return_time:
                        return minute * 60 + seconds
                    if minute >= 5 and seconds >= 20:
                        log.debug(f"生成下一点体力的时间为{minute}分{seconds}秒，符合葛朗台模式操作")
                        return True
            except:
                return False
        return False


def get_current_enkephalin():
    import cv2
    import numpy as np

    from module.ocr import ocr
    from utils.image_utils import ImageUtils

    enkephalin_bbox = ImageUtils.get_bbox(ImageUtils.load_image("enkephalin/enkephalin_now_bbox.png"))
    # 二值化可能抹掉斜杠或深色数字。先用同一帧的灰度图重试，省去等待下一帧的时间。
    for thresholds in ((110, None), (110, None), (150,)):
        try:
            screenshot = auto.take_screenshot()
            if screenshot is None:
                continue
            crop = ImageUtils.crop(np.asarray(screenshot), enkephalin_bbox)
            for threshold in thresholds:
                image = crop
                if threshold is not None:
                    _, image = cv2.threshold(crop, threshold, 255, cv2.THRESH_BINARY)
                texts = ocr.run(image).txts or ()
                text = "".join(texts).replace(" ", "")
                # 只取斜杠左边的完整数字，容忍斜杠前的杂点和右侧的箭头。
                if match := re.match(r"(\d+)\.?[/／]", text):
                    return int(match[1])
                # 高阈值下可能只剩当前值。拒绝把漏掉斜杠的两组数字拼成一个值。
                if threshold == 150 and len(texts) == 1 and re.fullmatch(r"\d{1,3}", texts[0].strip()):
                    return int(text)
        except (cv2.error, ValueError, TypeError):
            log.debug("读取当前体力失败，尝试下一帧", exc_info=True)
    return None


@begin_and_finish_time_log(task_name="体力换饼", calculate_time=False)
def make_enkephalin_module(
    cancel=True,
    skip=True,
    *,
    task_name: str = "体力换饼",
    on_stall: Callable[[str], None] | None = None,
):
    """体力换饼的模块
    Args:
        cancel (bool): 是否点击取消按钮 (即关闭换体界面)
        skip (bool): 是否遵循设置跳过换体 (优先于cfg.skip_enkephalin)
    """
    if skip and cfg.skip_enkephalin:
        return
    import time

    start_time = time.time()
    last_log_time = None
    first_popup_warning = True
    use_lunacy_threshold = 0.8
    all_in_threshold = 0.8
    popup_marker_threshold = 0.7
    open_panel_click_cooldown = 0.5
    last_open_panel_click_time = 0.0

    while True:
        now_time = time.time()
        if auto.get_restore_time() is not None:
            start_time = max(start_time, auto.get_restore_time())
        if 60 > now_time - start_time > 20 and int(now_time - start_time) % 10 == 0:
            if last_log_time is None or now_time - last_log_time > 5:
                msg = f"已尝试{task_name}超过{int(now_time - start_time)}秒，如果非电脑硬件配置不足，请确认是否执行了正确的语言配置"
                log.warning(msg)
                last_log_time = now_time
        if now_time - start_time > 60:
            if first_popup_warning and (last_log_time is None or now_time - last_log_time > 5):
                # only do it once
                first_popup_warning = False
                log.warning(f"已尝试{task_name}超过1分钟，脚本将停止运行，请先检查语言配置，或检查电脑配置是否支持")
                message = f"脚本卡死在{task_name}，请检查语言配置，或检查电脑配置是否支持"
                stall_callback = on_stall or get_task_hooks().on_enkephalin_stall
                if stall_callback is not None:
                    stall_callback(message)
        # 自动截图
        if auto.take_screenshot() is None:
            continue
        auto.mouse_to_blank()
        if auto.find_element("base/update_close_assets.png", model="clam") and auto.find_element(
            "home/drive_assets.png", model="normal"
        ):
            auto.click_element("base/update_close_assets.png")
            from tasks.base.back_init_menu import back_init_menu

            back_init_menu()
            start_time = time.time()
            continue
        if auto.find_element("base/renew_confirm_assets.png", model="clam") and auto.find_element(
            "home/drive_assets.png", model="normal"
        ):
            auto.click_element("base/renew_confirm_assets.png")
            from tasks.base.back_init_menu import back_init_menu

            back_init_menu()
            start_time = time.time()
            continue
        panel_visible = bool(
            auto.find_element("enkephalin/use_lunacy_assets.png", threshold=use_lunacy_threshold)
            or auto.find_element("enkephalin/enkephalin_cancel_assets.png", threshold=popup_marker_threshold)
            or auto.find_element("enkephalin/all_in_assets.png", threshold=all_in_threshold)
        )
        if not panel_visible:
            if now_time - last_open_panel_click_time >= open_panel_click_cooldown and auto.click_element(
                "home/enkephalin_box_assets.png",
                threshold=0.75,
                offset=False,
            ):
                last_open_panel_click_time = now_time
                sleep(0.5)
            continue
        if auto.click_element(
            "enkephalin/all_in_assets.png",
            threshold=all_in_threshold,
        ):
            sleep(0.2)
            if auto.take_screenshot() is None:
                continue
            auto.click_element("enkephalin/enkephalin_confirm_assets.png")
            sleep(0.4)
            if retry() is False:
                log.error(f"{task_name}时因网络原因执行失败")
                return False
            if cancel:
                auto.click_element("enkephalin/enkephalin_cancel_assets.png")
            return True
        elif panel_visible:
            # 如果可见换体界面但不可见全换按钮, 则说明上次操作未恢复初始界面
            if not auto.click_element("enkephalin/enkephalin_cancel_assets.png"):
                auto.mouse_click_blank()

        sleep(0.2)
        continue


@begin_and_finish_time_log(task_name="狂气换体", calculate_time=False)
def lunacy_to_enkephalin(times=0):
    make_enkephalin_module(cancel=False, skip=False, task_name="狂气换体")
    auto.click_element("enkephalin/use_lunacy_assets.png")
    sleep(0.5)
    Grandet = False
    lunacy_map = {
        1: "26",
        2: "52",
        3: "78",
    }

    def current_tier() -> int | None:
        matches = [
            tier
            for tier, price in lunacy_map.items()
            if auto.find_element(f"enkephalin/lunacy_spend_{price}_assets.png")
        ]
        return matches[0] if len(matches) == 1 else None

    def wait_for_tier(previous: int) -> int | None:
        # 首次按当前报价跳过已买档位。提交后只等紧邻的下一档，旧报价不能触发重买。
        for _ in range(6):
            if auto.take_screenshot() is not None:
                tier = current_tier()
                if previous == times and tier != previous:
                    return None
                if tier is not None and (not previous or tier == previous + 1):
                    return tier
            sleep(0.3)
        if previous:
            log.warning(f"未能确认第 {previous} 次换体后的报价变化，停止购买，不重复提交")
        return None

    tier = wait_for_tier(0) if times > 0 else None
    while tier is not None and tier <= times:
        if cfg.Dr_Grandet_mode:
            while get_the_timing() is False:
                if Grandet:
                    break
                sleep(2)
            Grandet = True

        # 等待体力回复时页面可能变化，确认按钮必须和复核后的报价来自同一帧。
        if auto.take_screenshot() is None or current_tier() != tier:
            log.warning("狂气换体确认前报价不一致，停止购买")
            break
        if not auto.click_element("enkephalin/enkephalin_confirm_assets.png"):
            log.warning("未找到狂气换体确认按钮，停止购买")
            break
        sleep(1)
        if retry() is False:
            log.error("狂气换体时重试失败")
            break
        tier = wait_for_tier(tier)

    auto.click_element("enkephalin/enkephalin_cancel_assets.png")
    sleep(1)
    make_enkephalin_module(skip=False)
