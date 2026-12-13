import random
from datetime import datetime
from threading import Event
from time import time

from playsound3 import playsound

from module.automation import auto
from module.config import TeamSetting, cfg
from module.controller import GameBackend, get_active_backend, release_backend
from module.decorator.decorator import begin_and_finish_time_log
from module.logger import log
from module.system_actions import (
    execute_after_completion,
    get_after_completion_config,
)
from tasks.base.back_init_menu import back_init_menu
from tasks.base.make_enkephalin_module import (
    lunacy_to_enkephalin,
    make_enkephalin_module,
)
from tasks.base.retry_monitor import retry_monitor
from tasks.base.task_hooks import TaskHooks, get_task_hooks
from tasks.battle import battle
from tasks.daily.get_prize import get_mail_prize, get_pass_prize
from tasks.daily.luxcavation import EXP_luxcavation, thread_luxcavation
from tasks.mirror.mirror import Mirror
from tasks.teams.team_formation import select_battle_team
from utils.path_manager import path_manager
from utils.utils import calculate_the_teams, check_hard_mirror_time, get_day_of_week


@begin_and_finish_time_log(task_name="一次经验本")
# 一次经验本的过程
def onetime_EXP_process(combat_count: int = 1):
    if cfg.targeted_teaming_EXP:
        team = cfg.get_value(f"EXP_day_{calculate_the_teams()}")
    else:
        team = cfg.daily_teams
    EXP_luxcavation(combat_count)
    select_battle_team(team)
    if battle.to_battle() is False:
        return False
    battle.fight(combat_count=combat_count)
    back_init_menu()
    make_enkephalin_module()


@begin_and_finish_time_log(task_name="一次纽本")
# 一次纽本的过程
def onetime_thread_process(combat_count: int = 1):
    if cfg.targeted_teaming_thread:
        team = cfg.get_value(f"thread_day_{get_day_of_week()}")
    else:
        team = cfg.daily_teams
    thread_luxcavation(combat_count)
    select_battle_team(team)
    if battle.to_battle() is False:
        return False
    battle.fight(combat_count=combat_count)
    back_init_menu()
    make_enkephalin_module()


@begin_and_finish_time_log(task_name="一次镜牢")
# 一次镜牢的过程
def onetime_mir_process(team_setting: TeamSetting, team_num: int):
    # 实时检查是否需要切换到困难镜牢
    if cfg.auto_hard_mirror and check_hard_mirror_time():
        log.info("检测到新的困牢周期，实时切换困难镜牢，设置困牢次数为3")
        cfg.set_value("last_auto_change", datetime.now().timestamp())
        cfg.set_value("hard_mirror", True)
        cfg.set_value("hard_mirror_chance", 3)

    # 进行一次镜牢
    try:
        mirror_adventure = Mirror(team_setting, team_num)
        if mirror_adventure.run():
            del mirror_adventure
            mirror_adventure = None
            back_init_menu()
            make_enkephalin_module()
            return True
        else:
            return False
    except Exception as e:
        log.exception(f"镜牢行动出错: {e}")
        return False


def to_get_reward():
    if not (cfg.claim_mission_rewards or cfg.claim_battle_pass_rewards or cfg.claim_mail_rewards):
        return
    back_init_menu()
    if cfg.claim_mission_rewards or cfg.claim_battle_pass_rewards:
        if not get_pass_prize(claim_missions=cfg.claim_mission_rewards, claim_rewards=cfg.claim_battle_pass_rewards):
            return
        back_init_menu()
    if cfg.claim_mail_rewards:
        get_mail_prize()
        back_init_menu()


def init_game():
    log.debug("初始化游戏")
    backend = get_active_backend()
    log.debug(f"使用游戏控制后端: {backend.capabilities.display_name}")
    backend.connect()
    auto.init_input()
    backend.start_game()
    backend.prepare_window()


def _warn_if_game_monitor_hdr_enabled(hooks: TaskHooks | None = None) -> None:
    backend = get_active_backend()
    if not backend.capabilities.supports_hdr_check or not bool(cfg.get_value("experimental_hdr_warning", True)):
        return

    if not backend.is_hdr_enabled():
        return

    log.warning("检测到游戏所在显示器已开启 HDR，可能导致图像识别问题")
    active_hooks = hooks or get_task_hooks()
    if active_hooks.on_hdr_warning is not None:
        acknowledged = Event()
        active_hooks.on_hdr_warning(acknowledged)
        acknowledged.wait()


def Resonate_with_Ahab():
    random_number = random.randint(1, 4)
    playsound(f"assets/audio/This_is_all_your_fault_{random_number}.mp3", block=False)


def _batch_combat(process_fn, times, max_times):
    """按 max_times 分批执行战斗"""
    if times <= 0:
        return
    if times > max_times:
        once = max_times
        total = times // max_times
        last = times % max_times
    else:
        once = times
        total = 0
        last = times
    for _ in range(total):
        process_fn(once)
    if last > 0:
        process_fn(last)


def _single_combat_run(exp_times, thread_times):
    for _ in range(exp_times):
        onetime_EXP_process()
    for _ in range(thread_times):
        onetime_thread_process()


def Daily_task_wrapper(get_reward=None):
    def wrapper():
        back_init_menu()
        make_enkephalin_module()
        exp_times = cfg.set_EXP_count
        if get_reward and get_reward == "EXP":
            exp_times -= 1
        thread_times = cfg.set_thread_count
        if get_reward and get_reward == "thread":
            thread_times -= 1
        if cfg.config.use_continuous_combat and cfg.use_continuous_combat_select > 0:
            max_times = cfg.use_continuous_combat_select
            _batch_combat(onetime_EXP_process, exp_times, max_times)
            _batch_combat(onetime_thread_process, thread_times, max_times)
        else:
            _single_combat_run(exp_times, thread_times)

    return wrapper


def Buy_enkephalin():
    times = cfg.set_lunacy_to_enkephalin
    back_init_menu()
    lunacy_to_enkephalin(times=times)


def Mirror_task(hooks: TaskHooks | None = None):
    active_hooks = hooks or get_task_hooks()
    # 判断执行镜牢任务的次数
    mir_times = cfg.set_mirror_count
    if cfg.infinite_dungeons:
        mir_times = 9999
    if cfg.save_rewards and cfg.hard_mirror:
        mir_times = 1
        log.info("启用了保存困牢奖励，将只执行一次困牢，并且不结算")
    finish_times = 0
    if active_hooks.on_mirror_progress is not None:
        active_hooks.on_mirror_progress(0, mir_times)
    cfg.normalize_and_sync_team_state(persist=False)
    # 开始执行镜牢任务
    while mir_times > 0:
        # 检测配置的队伍能否顺利执行
        useful = False
        hard = bool(cfg.hard_mirror)
        teams_be_select = cfg.get_value("teams_be_select")
        for index in (i for i, t in enumerate(teams_be_select) if t is True):
            team_setting = cfg.config.teams[f"{index + 1}"]
            if team_setting.fixed_team_use is False:
                useful = True
                break
            if team_setting.fixed_team_use_select == 1 and hard is False:
                useful = True
                break
            if team_setting.fixed_team_use_select == 0 and hard is True:
                useful = True
                break
        if useful is False:
            break

        if not cfg.teams_active_queue:
            break

        team_num = cfg.teams_active_queue[0]
        team_setting = cfg.config.teams[f"{team_num}"]
        # 如果该队伍固定了用途，且用途不符合当前情况，将队首队伍轮转到队尾
        if team_setting.fixed_team_use:
            if (team_setting.fixed_team_use_select == 0 and not cfg.hard_mirror) or (
                team_setting.fixed_team_use_select == 1 and cfg.hard_mirror
            ):
                cfg.rotate_team_queue()
                continue
        # 执行一次镜牢任务，根据执行结果进行处理
        mirror_result = onetime_mir_process(team_setting, team_num)
        if mirror_result:
            cfg.rotate_team_queue()
            mir_times -= 1
            if cfg.hard_mirror and cfg.auto_hard_mirror:
                chance = cfg.hard_mirror_chance - 1
                cfg.set_value("hard_mirror_chance", chance)
                if chance == 0:
                    cfg.set_value("hard_mirror", False)

            # 更新进度条
            finish_times += 1
            if active_hooks.on_mirror_progress is not None:
                active_hooks.on_mirror_progress(finish_times, mir_times)
            msg = f"已完成 {finish_times} 次镜牢"
            log.info(msg)
            if finish_times == 1 and cfg.re_claim_rewards:  # 完成第一次镜牢后重新领取奖励
                to_get_reward()

    if active_hooks.on_mirror_finished is not None:
        active_hooks.on_mirror_finished()
    if cfg.re_claim_rewards and finish_times > 1:
        to_get_reward()


def script_task(hooks: TaskHooks | None = None) -> None | int:
    active_hooks = hooks or get_task_hooks()
    backend = get_active_backend()
    try:
        return _run_script_tasks(backend, active_hooks)
    except BaseException:
        # 正常结束时 _run_script_tasks 已按顺序恢复窗口、执行收尾动作并释放连接，这里只处理中途退出
        release_backend(backend)
        raise


def _run_script_tasks(backend: GameBackend, active_hooks: TaskHooks) -> None | int:
    start_time = time()
    # 获取（启动）游戏对游戏窗口进行设置
    init_game()
    _warn_if_game_monitor_hdr_enabled(active_hooks)

    if cfg.skip_enkephalin:
        log.info("设置了跳过合成脑啡肽，将不会自动合成\nSet to skip make enkephalin, it will not to do")
    if backend.capabilities.supports_render_scale_check and backend.get_rendering_scale() == 2:
        log.warning("当前游戏渲染比例为低, 可能会导致识别错误, 建议设置为中或更高")
    if backend.capabilities.supports_window_resize and cfg.set_win_size == 720:
        log.warning("当前游戏分辨率为1280*720, 可能会导致识别错误或卡死, 建议设置为更高分辨率")

    path_manager.initialize_paths()
    auto.clear_img_cache()
    log.debug(f"初始化图片路径: {path_manager.pic_path}")
    retry_monitor.start()

    if cfg.resonate_with_Ahab:
        Resonate_with_Ahab()

    # 如果是战斗中，先处理战斗
    get_reward = None
    if auto.click_element("battle/turn_assets.png", take_screenshot=True):
        get_reward = battle.fight()

    task_list = []
    # 执行日常刷本任务
    if cfg.daily_task:
        task_list.append(Daily_task_wrapper(get_reward=get_reward))

    # 执行奖励领取任务
    if cfg.get_reward:
        task_list.append(to_get_reward)

    # 执行狂气换饼任务
    if cfg.buy_enkephalin:
        task_list.append(Buy_enkephalin)

    # 执行镜牢任务
    if cfg.mirror:
        task_list.append(lambda: Mirror_task(hooks=active_hooks))

    for task in task_list:
        task()

    # 任务已结束，这里只恢复游戏窗口样式，避免把前台重新切回游戏。
    backend.reset_window(activate=False)

    log.info("脚本任务已经完成")
    dt_start = datetime.fromtimestamp(start_time)
    dt_end = datetime.fromtimestamp(time())
    duration = dt_end - dt_start
    secends = duration.total_seconds()
    minutes, seconds = divmod(secends, 60)
    hours, minutes = divmod(minutes, 60)
    run_time = f"{int(hours):02}:{int(minutes):02}:{int(seconds):02}"
    if active_hooks.on_task_completed is not None:
        active_hooks.on_task_completed(run_time)
    if cfg.resonate_with_Ahab:
        Resonate_with_Ahab()

    should_exit_aalc = False
    # 收尾动作可能主动关闭游戏或模拟器。先停止截图监控，避免设备消失
    # 被误判为断链并触发自动恢复，重新拉起刚关闭的模拟器。
    retry_monitor.stop()
    actions, power_action = get_after_completion_config()
    try:
        should_exit_aalc = execute_after_completion(actions, power_action)
    except Exception:
        log.exception("脚本结束后的操作失败")

    backend.cleanup()

    if should_exit_aalc:
        return 0
    return None
