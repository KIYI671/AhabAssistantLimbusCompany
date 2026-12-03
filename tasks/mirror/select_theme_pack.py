from time import monotonic, sleep

from module.automation import auto
from module.config import cfg, theme_list
from module.decorator.decorator import begin_and_finish_time_log
from module.game_data.theme_pack_matching import identify_theme_pack
from module.game_data.theme_packs import load_theme_pack_names
from module.logger import log
from tasks.base.back_init_menu import back_init_menu
from utils.path_manager import path_manager

THEME_PACK_NAMES = load_theme_pack_names()


def recognize_theme_pack(ocr_lines: list[str]) -> int | None:
    """认出卡包的主题包 ID；游戏语言未知时用认出时的语言同步 path_manager"""
    result = identify_theme_pack(ocr_lines, path_manager.current_language)
    if result is None:
        return None
    theme_pack_id, language = result
    if path_manager.current_language != language:
        path_manager.set_language(language)
        if language == "en" and path_manager.eliminate_zh_cn_paths():
            auto.clear_img_cache()
    return theme_pack_id


def _drag_select_pack(pack, *, timeout: float = 6.0, interval: float = 0.5) -> bool:
    # 拖拽一次，连续三次截图均未识别到卡包及选包页标志且识别到后续页面，才返回 True。
    auto.mouse_drag_down(pack[0], pack[1])
    deadline = monotonic() + timeout
    confirmed_frames = 0
    while monotonic() < deadline:
        screenshot = auto.take_screenshot(interval=interval)
        if monotonic() >= deadline:
            break
        if screenshot is None:
            confirmed_frames = 0
        else:
            packs = auto.find_element(
                "mirror/theme_pack/theme_pack_features.png", find_type="image_with_multiple_targets"
            )
            selected = (
                not packs
                and not auto.find_element("mirror/theme_pack/feature_theme_pack_assets.png")
                and (
                    auto.find_element("mirror/road_in_mir/legend_assets.png")
                    or auto.find_element("mirror/road_in_mir/event_effect_button.png", threshold=0.75)
                    or auto.find_element("mirror/road_in_mir/select_encounter_reward_card_assets.png")
                )
            )
            confirmed_frames = confirmed_frames + 1 if selected else 0
            if confirmed_frames >= 3:
                return True
        sleep(min(interval, max(0, deadline - monotonic())))
    log.info("未能确认卡包选择成功，重试")
    return False


def get_theme_pack_difficulty():
    if auto.find_element("mirror/theme_pack/normal_assets.png", take_screenshot=True):
        return "normal"
    if auto.find_element("mirror/theme_pack/hard_assets.png"):
        return "hard"


def switch_theme_pack_difficulty(hard_mode=False):
    target = "hard" if hard_mode else "normal"
    current = get_theme_pack_difficulty()
    if current is None:
        log.info("无法确认当前镜牢主题包难度，继续选择主题包")
        return
    if current == target:
        return
    if not auto.click_element(f"mirror/theme_pack/{current}_assets.png"):
        log.info("无法确认当前镜牢主题包难度，继续选择主题包")
        return
    sleep(2)  # 等待难度切换动画结束及主题包重新加载
    switched = get_theme_pack_difficulty()
    log.info(f"镜牢主题包难度切换{'成功' if switched == target else '失败'}: {current} -> {switched}")


@begin_and_finish_time_log(task_name="选择镜牢主题包")
# 选择镜牢主题包
def select_theme_pack(hard_mode=False, floor=None, team_num=None, use_custom_theme_pack_weight=False):
    loop_count = 30
    auto.model = "clam"
    scale = cfg.set_win_size / 1080
    weight_config = theme_list.get_effective_weights(team_num, use_custom_theme_pack_weight)
    theme_pack_weights = weight_config["theme_pack_weights"]
    # 认不出的卡包（游戏新增、OCR 没读出来）用的兜底权重
    unknown_weight = weight_config["unknown_weight"]
    refresh_times = 3
    if auto.find_element("mirror/road_in_mir/legend_assets.png", take_screenshot=True):
        return
    while True:
        # 自动截图
        if auto.take_screenshot() is None:
            continue

        try:
            if floor == 5 and cfg.select_event_pack:
                if all_theme_pack := auto.find_element(
                    "mirror/theme_pack/theme_pack_features.png",
                    find_type="image_with_multiple_targets",
                ):
                    all_theme_pack.sort(key=lambda pos: (pos[0], pos[1]))
                    log.debug(f"选择卡包: {all_theme_pack[0]}")
                    if not _drag_select_pack(all_theme_pack[0]):
                        break
                    msg = "此次主题包选择了最左边的（活动）卡包"
                    log.info(msg)
                    return
            weight_list = []
            pack_name = []
            if all_theme_pack := auto.find_element(
                "mirror/theme_pack/theme_pack_features.png",
                find_type="image_with_multiple_targets",
                take_screenshot=True,
            ):
                if floor == 5 and cfg.skip_event_pack:
                    all_theme_pack.sort(key=lambda pos: (pos[0], pos[1]))
                    all_theme_pack.pop(0)  # 删除最左边的卡包
                for pack in all_theme_pack:
                    top_left = (
                        max(pack[0] - 210 * scale, 0),
                        max(pack[1] - 60 * scale, 0),
                    )
                    bottom_right = (
                        min(pack[0] + 60 * scale, cfg.set_win_size * 16 / 9),
                        min(pack[1] + 390 * scale, cfg.set_win_size),
                    )
                    crop = (top_left[0], top_left[1], bottom_right[0], bottom_right[1])
                    theme_pack_id = recognize_theme_pack(auto.get_text_from_screenshot(crop))
                    if theme_pack_id is None:
                        theme_pack_weight = unknown_weight
                        theme_pack_name = "unknown"
                    else:
                        theme_pack_weight = theme_pack_weights.get(theme_pack_id, unknown_weight)
                        theme_pack_name = f"{theme_pack_id} {THEME_PACK_NAMES[theme_pack_id].for_language(path_manager.current_language)}"

                    weight_list.append(theme_pack_weight)  # 采用最大值的形式，权重越大，优先级越高
                    pack_name.append(theme_pack_name)

                # 选择权重最大的主题包
                max_weight = max(weight_list)
                log.debug(f"当前主题包权重列表：{list(zip(pack_name, weight_list))}")
                # 如果存在权重最大值大于等于优选阈值的主题包，则选择该主题包
                if max_weight >= weight_config["preferred_thresholds"]:
                    max_index = weight_list.index(max_weight)
                    pack = all_theme_pack[max_index]
                    log.debug(f"选择卡包: {pack}")
                    if not _drag_select_pack(pack):
                        break
                    msg = f"此次选择卡包：{pack_name[max_index]}"
                    log.info(msg)
                    return

        except Exception as e:
            log.error(f"识别主题包出错:{e}")
            continue

        if refresh_times >= 0 and auto.click_element("mirror/theme_pack/refresh_assets.png"):
            refresh_times -= 1
            auto.mouse_to_blank()
            sleep(1)
            continue
        if refresh_times >= 0 and loop_count < 15:
            auto.mouse_to_blank(move_back=False)

        # 如果多次刷新仍无达到优选阈值的主题包，则选择权重最大的主题包
        if refresh_times <= 0:
            try:
                max_weight = max(weight_list)
                max_index = weight_list.index(max_weight)
                pack = all_theme_pack[max_index]
                log.debug(f"选择卡包: {pack}")
                if not _drag_select_pack(pack):
                    break
                log.debug("无匹配最低阈值的主题包，选择最高权重主题包")
                msg = f"无匹配最低阈值的主题包，选择最高权重主题包\n此次选择卡包：{pack_name[max_index]}"
                log.info(msg)
                return
            except Exception as e:
                log.error(f"选择主题包出错:{e},尝试回到初始界面")
                back_init_menu()
                break

        loop_count -= 1
        if loop_count < 20:
            auto.model = "normal"
        if loop_count < 10:
            auto.model = "aggressive"
        if loop_count < 0:
            log.error("无法选取主题包,尝试回到初始界面")
            back_init_menu()
            break
    log.error("无法选取主题包,尝试回到初始界面")
    back_init_menu()
