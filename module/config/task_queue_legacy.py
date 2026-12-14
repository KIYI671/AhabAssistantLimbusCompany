from module.after_completion_types import (
    POWER_ACTION_NONE,
    serialize_power_action,
)

_LEGACY_DEFAULTS: dict = {
    "daily_task": False,
    "set_EXP_count": 1,
    "set_thread_count": 3,
    "daily_teams": 1,
    "targeted_teaming_EXP": False,
    "EXP_day_1_2": 1,
    "EXP_day_3_4": 1,
    "EXP_day_5_6": 1,
    "EXP_day_7": 1,
    "targeted_teaming_thread": False,
    "use_continuous_combat": False,
    "use_continuous_combat_select": 1,
    "get_reward": False,
    "claim_mission_rewards": True,
    "claim_battle_pass_rewards": True,
    "claim_mail_rewards": True,
    "buy_enkephalin": False,
    "set_lunacy_to_enkephalin": 2,
    "Dr_Grandet_mode": False,
    "mirror": False,
    "set_mirror_count": 1,
    "hard_mirror": False,
    "no_weekly_bonuses": False,
    "floor_3_exit": False,
    "infinite_dungeons": False,
    "save_rewards": False,
    "hard_mirror_single_bonuses": False,
    "select_event_pack": False,
    "skip_event_pack": False,
    "re_claim_rewards": False,
    "not_skip_whitegossypium": False,
    "fight_to_last_man": False,
}
_LEGACY_DEFAULTS.update({f"thread_day_{i}": 1 for i in range(1, 8)})

LEGACY_TASK_KEYS: tuple[str, ...] = tuple(_LEGACY_DEFAULTS)
LEGACY_PAGE_TO_SELECTION = ("set_windows", "daily", "reward", "enkephalin", "mirror")


def _legacy_flag(value) -> int:
    try:
        return min(2, max(0, int(value or 0)))
    except (TypeError, ValueError):
        return 0


def legacy_tasks(old: dict) -> list[dict]:
    def get(key: str):
        value = old.get(key)
        return _LEGACY_DEFAULTS[key] if value is None else value

    reward = {
        "missions": bool(get("claim_mission_rewards")),
        "battle_pass": bool(get("claim_battle_pass_rewards")),
        "mail": bool(get("claim_mail_rewards")),
    }
    daily = {
        "id": "daily",
        "type": "daily",
        "enabled": bool(get("daily_task")),
        "exp_count": int(get("set_EXP_count")),
        "thread_count": int(get("set_thread_count")),
        "team": int(get("daily_teams")),
        "continuous_combat": bool(get("use_continuous_combat")),
        "continuous_combat_max": max(1, int(get("use_continuous_combat_select"))),
        "exp_targeted": bool(get("targeted_teaming_EXP")),
        "exp_team_1_2": int(get("EXP_day_1_2")),
        "exp_team_3_4": int(get("EXP_day_3_4")),
        "exp_team_5_6": int(get("EXP_day_5_6")),
        "exp_team_7": int(get("EXP_day_7")),
        "thread_targeted": bool(get("targeted_teaming_thread")),
        **{f"thread_team_{i}": int(get(f"thread_day_{i}")) for i in range(1, 8)},
    }
    mirror = {
        "id": "mirror",
        "type": "mirror",
        "enabled": bool(get("mirror")),
        "count": int(get("set_mirror_count")),
        "infinite": bool(get("infinite_dungeons")),
        "hard_mirror": _legacy_flag(get("hard_mirror")),
        "no_weekly_bonuses": _legacy_flag(get("no_weekly_bonuses")),
        "hard_single_bonuses": bool(get("hard_mirror_single_bonuses")),
        "save_rewards": bool(get("save_rewards")),
        "floor_3_exit": bool(get("floor_3_exit")),
        "select_event_pack": bool(get("select_event_pack")),
        "skip_event_pack": bool(get("skip_event_pack")),
        "not_skip_whitegossypium": bool(get("not_skip_whitegossypium")),
        "fight_to_last_man": bool(get("fight_to_last_man")),
    }
    tasks = [
        daily,
        {"id": "reward", "type": "reward", "enabled": bool(get("get_reward")), **reward},
        {
            "id": "enkephalin",
            "type": "enkephalin",
            "enabled": bool(get("buy_enkephalin")),
            "lunacy_times": min(3, max(0, int(get("set_lunacy_to_enkephalin")))),
            "dr_grandet": bool(get("Dr_Grandet_mode")),
        },
        mirror,
    ]
    # 旧版镜牢的「再次领取奖励」改为排在镜牢后面的一条领奖任务，只在镜牢运行时领奖
    if get("re_claim_rewards") and any(reward.values()):
        tasks.append({"id": "mirror_reward", "type": "reward", "enabled": mirror["enabled"], **reward})
    return tasks


def migrate_legacy_config(old: dict) -> None:
    """第一步迁移：旧版主界面平铺任务键 → task_queue；保留 autodaily* 供第二步迁移。"""
    if "task_queue" not in old:
        old["task_queue"] = legacy_tasks(old)

    page = old.pop("default_page", None)
    if "last_selected_task" not in old:
        try:
            old["last_selected_task"] = LEGACY_PAGE_TO_SELECTION[int(page)]
        except (TypeError, ValueError, IndexError):
            old["last_selected_task"] = "set_windows"

    # 旧版 keep_after_completion=False 时启动会清空收尾动作，因此默认收尾是空动作
    if old.pop("keep_after_completion", True) is False:
        old["after_completion_actions"] = []
        old["after_completion_power_action"] = serialize_power_action(POWER_ACTION_NONE)

    for key in LEGACY_TASK_KEYS:
        old.pop(key, None)
