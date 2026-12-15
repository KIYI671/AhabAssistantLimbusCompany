"""主任务实例的配置边界。编队资料、每周加成次数等账号状态由所有任务共享。"""

import re
from collections.abc import Callable
from threading import RLock

from pydantic import ValidationError

from module.logger import log

from .config_typing import ConfigModel, TaskInstance

# 顺序由旧版定时任务的四个布尔值约定，与用户排序无关。
TASK_FIELDS = {
    "daily_task": (
        "set_EXP_count",
        "set_thread_count",
        "daily_teams",
        "use_continuous_combat",
        "use_continuous_combat_select",
        "targeted_teaming_EXP",
        "targeted_teaming_thread",
        "EXP_day_1_2",
        "EXP_day_3_4",
        "EXP_day_5_6",
        "EXP_day_7",
        *(f"thread_day_{i}" for i in range(1, 8)),
    ),
    "get_reward": ("claim_mission_rewards", "claim_battle_pass_rewards", "claim_mail_rewards"),
    "buy_enkephalin": ("set_lunacy_to_enkephalin", "Dr_Grandet_mode"),
    "mirror": (
        "set_mirror_count",
        "hard_mirror",
        "no_weekly_bonuses",
        "floor_3_exit",
        "infinite_dungeons",
        "save_rewards",
        "hard_mirror_single_bonuses",
        "select_event_pack",
        "skip_event_pack",
        "re_claim_rewards",
        "not_skip_whitegossypium",
        "fight_to_last_man",
        "mirror_keyboard_navigation",
        "mirror_keyboard_simple_pathfinding",
        "teams_active_queue",
        "teams_be_select",
        "teams_be_select_num",
        "teams_order",
    ),
}


TASK_KINDS = tuple(TASK_FIELDS)
SCHEDULES = ("autodaily", "autodaily2", "autodaily3", "autodaily4")


def task_kind(task_id: str) -> str:
    return task_id.partition("#")[0]


def task_options(model: ConfigModel, kind: str) -> dict:
    return model.model_dump(include=set(TASK_FIELDS[kind]))


def load_task_queue(defaults: dict, saved: dict) -> ConfigModel:
    """兼容旧的固定顺序和早期草稿。新格式允许主动移除任意任务，甚至全部移除。"""
    order = saved.get("task_order")
    instances = saved.get("task_settings")
    draft_order = isinstance(order, list) and "task_settings" not in saved
    if not isinstance(order, list):
        order = defaults["task_order"]
    if not isinstance(instances, dict):
        order = [*order, *defaults["task_order"]]
        instances = {}

    base = {**defaults, **saved, "task_settings": {}, "task_order": []}
    model = ConfigModel(**base)
    for task_id in order:
        if not isinstance(task_id, str) or task_id in model.task_order:
            continue
        kind = task_kind(task_id)
        if kind not in TASK_FIELDS:
            continue
        if task_id != kind:
            if task_id not in instances or not re.fullmatch(r"(?:[2-9]|[1-9][0-9]+)", task_id.partition("#")[2]):
                continue
            try:
                instance = TaskInstance.model_validate(instances[task_id])
                # 仅允许本类任务的字段，并复用主配置的类型校验和转换。
                options = {k: v for k, v in instance.options.items() if k in TASK_FIELDS[kind]}
                validated = ConfigModel(**{**base, **options})
                instance.options = task_options(validated, kind)
            except ValidationError:
                log.warning("任务 %s 设置无效，已禁用该项并恢复默认配置", task_id)
                instance = TaskInstance(options=task_options(model, kind))
            # 右键设置的永久选项值为 2，临时选项在重启后清除。
            if kind == "mirror":
                for key in ("hard_mirror", "no_weekly_bonuses"):
                    if instance.options[key] < 2:
                        instance.options[key] = False
            model.task_settings[task_id] = instance
        model.task_order.append(task_id)
    # 早期草稿的页面下标随拖拽变化，迁移到固定的页面编号。
    page = model.default_page
    if draft_order and isinstance(page, int) and 1 <= page <= len(model.task_order):
        model.default_page = TASK_KINDS.index(model.task_order[page - 1]) + 1
    return model


class TaskQueue:
    """维护一个配置模型内的任务身份、顺序和勾选状态。不依赖界面或执行器。"""

    def __init__(self, model: ConfigModel, lock: RLock, save: Callable[[], None]):
        self._model = model
        self._lock = lock
        self._save = save

    def options(self, task_id: str) -> dict | None:
        instance = self._model.task_settings.get(task_id)
        return instance.options if instance else None

    def enabled(self, task_id: str) -> bool:
        instance = self._model.task_settings.get(task_id)
        return instance.enabled if instance else getattr(self._model, task_id)

    def set_enabled(self, task_id: str, enabled: bool) -> None:
        with self._lock:
            if task_id not in self._model.task_order:
                raise KeyError(task_id)
            instance = self._model.task_settings.get(task_id)
            if instance:
                instance.enabled = enabled
            else:
                setattr(self._model, task_id, enabled)
            self._save()

    def selected(self) -> list[str]:
        with self._lock:
            return [task_id for task_id in self._model.task_order if self.enabled(task_id)]

    def reorder(self, order: list[str]) -> None:
        with self._lock:
            if sorted(order) != sorted(self._model.task_order):
                raise ValueError("排序不能增删任务")
            self._model.task_order = list(order)
            self._save()

    def add(self, kind: str) -> str:
        if kind not in TASK_FIELDS:
            raise ValueError(kind)
        with self._lock:
            model = self._model
            task_id = kind
            number = 1
            while task_id in model.task_order:
                number += 1
                task_id = f"{kind}#{number}"
            if task_id == kind:
                setattr(model, kind, False)
            else:
                model.task_settings[task_id] = TaskInstance(options=task_options(model, kind))
            model.task_order.append(task_id)
            self._save()
            return task_id

    def remove(self, task_id: str) -> None:
        with self._lock:
            model = self._model
            model.task_order.remove(task_id)
            if task_id in model.task_settings:
                del model.task_settings[task_id]
            else:
                setattr(model, task_id, False)
                # 重新添加原任务时，旧定时计划不应自动勾选它。
                index = TASK_KINDS.index(task_id)
                for schedule in SCHEDULES:
                    flags = getattr(model, f"{schedule}_task")
                    if index < len(flags):
                        flags[index] = False
            self._save()

    def scheduled(self, schedule: str) -> set[str]:
        flags = getattr(self._model, f"{schedule}_task")
        selected = {kind for kind, enabled in zip(TASK_KINDS, flags) if enabled}
        selected.update(key for key, item in self._model.task_settings.items() if schedule in item.schedules)
        return selected.intersection(self._model.task_order)

    def set_schedule(self, schedule: str, selected: set[str]) -> None:
        if schedule not in SCHEDULES:
            raise ValueError(schedule)
        with self._lock:
            for key, instance in self._model.task_settings.items():
                schedules = set(instance.schedules)
                if key in selected:
                    schedules.add(schedule)
                else:
                    schedules.discard(schedule)
                instance.schedules = sorted(schedules)
            setattr(self._model, f"{schedule}_task", [kind in selected for kind in TASK_KINDS])
            self._save()
