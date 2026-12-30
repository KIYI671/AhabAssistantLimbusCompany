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


def _is_on_lunacy_tab() -> bool:
    lunacy_markers = (
        "enkephalin/lunacy_assets.png",
        "enkephalin/lunacy_spend_26_assets.png",
        "enkephalin/lunacy_spend_52_assets.png",
        "enkephalin/lunacy_spend_78_assets.png",
    )
    if any(auto.find_element(marker) for marker in lunacy_markers):
        return True
    return bool(
        auto.find_element("enkephalin/enkephalin_cancel_assets.png", threshold=0.7)
        and not auto.find_element("enkephalin/all_in_assets.png", threshold=0.8)
    )


def _open_use_lunacy_tab(max_attempts: int = 3) -> bool:
    for _ in range(max_attempts):
        if auto.take_screenshot() is None:
            sleep(0.3)
            continue
        if _is_on_lunacy_tab():
            return True
        if auto.click_element("enkephalin/use_lunacy_assets.png"):
            sleep(0.5)
            if auto.take_screenshot() is not None and _is_on_lunacy_tab():
                return True
            continue
        if auto.find_element("enkephalin/enkephalin_cancel_assets.png", threshold=0.7):
            pos = auto.get_template_position("enkephalin/use_lunacy_assets.png", "center")
            if pos is not None:
                log.debug("使用狂气按钮模板未命中，使用模板锚点坐标点击切换")
                auto.mouse_click(*pos)
                sleep(0.5)
                if auto.take_screenshot() is not None and _is_on_lunacy_tab():
                    return True
    log.warning("未能切换到使用狂气页面，跳过本次狂气换体")
    return False


@begin_and_finish_time_log(task_name="狂气换体", calculate_time=False)
def lunacy_to_enkephalin(times=0):
    if times <= 0:
        make_enkephalin_module(cancel=True, skip=False, task_name="狂气换体")
        return
    if make_enkephalin_module(cancel=False, skip=False, task_name="狂气换体") is False:
        return
    if not _open_use_lunacy_tab():
        auto.click_element("enkephalin/enkephalin_cancel_assets.png")
        return
    Grandet = False
    lunacy_map = {
        1: "26",
        2: "52",
        3: "78",
    }
    forward = True
    # 前向模式标识 处于判断当前换体次数时
    time = 1
    while time < times + 1:
        if auto.take_screenshot() is None:
            sleep(0.5)
            if auto.take_screenshot() is None:
                log.error("狂气换体时截图失败")
                break
        used_lunacy = lunacy_map.get(time)
        if not used_lunacy:
            log.error(f"无法识别的狂气换体次数: {time}")
            break
        lunacy_asset = f"enkephalin/lunacy_spend_{used_lunacy}_assets.png"
        if auto.find_element(lunacy_asset):
            forward = False
            # 葛朗台模式
            if cfg.Dr_Grandet_mode:
                while get_the_timing() is False:
                    if Grandet:
                        break
                    sleep(2)
                Grandet = True
            auto.click_element("enkephalin/enkephalin_confirm_assets.png")
            sleep(1)
            if retry() is False:
                log.error("狂气换体时重试失败")
                break
        elif not forward:
            forward = True
            # 非前向模式时, 遇到寻找失败可能是上一次点击时出错
            # 回退至上次换体并重复执行一次
            time -= 1
            continue
        if time == times:
            # 最后一步时, 检查是否成功换体
            if forward:
                # 如果是前向模式, 则说明换体成功, 直接退出
                break
            # 如果是非前向模式, 则说明至少换过一次体力
            if auto.find_element(lunacy_asset):
                # 如果仍然可见, 则说明换体失败, 继续尝试
                continue

        time += 1
    auto.click_element("enkephalin/enkephalin_cancel_assets.png")
    sleep(1)
    make_enkephalin_module(skip=False)
