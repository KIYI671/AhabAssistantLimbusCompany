import uuid
from typing import Annotated, Literal, Union

from pydantic import BaseModel, ConfigDict, Field, field_validator

from module.after_completion_types import (
    normalize_after_completion_config,
    serialize_after_actions,
    serialize_power_action,
)

TaskType = Literal["daily", "reward", "enkephalin", "mirror"]
TASK_TYPES: tuple[str, ...] = ("daily", "reward", "enkephalin", "mirror")


def new_task_id() -> str:
    return uuid.uuid4().hex[:8]


class TaskBase(BaseModel):
    model_config = ConfigDict(validate_assignment=True)

    id: str = Field(default_factory=new_task_id)
    enabled: bool = True
    name: str | None = None


class DailyTask(TaskBase):
    type: Literal["daily"] = "daily"
    exp_count: int = Field(default=1, ge=0)
    thread_count: int = Field(default=3, ge=0)
    team: int = 1
    continuous_combat: bool = False
    continuous_combat_max: int = 1
    exp_targeted: bool = False
    exp_team_1_2: int = 1
    exp_team_3_4: int = 1
    exp_team_5_6: int = 1
    exp_team_7: int = 1
    thread_targeted: bool = False
    thread_team_1: int = 1
    thread_team_2: int = 1
    thread_team_3: int = 1
    thread_team_4: int = 1
    thread_team_5: int = 1
    thread_team_6: int = 1
    thread_team_7: int = 1

    @field_validator("continuous_combat_max")
    @classmethod
    def _at_least_one(cls, v: int) -> int:
        return max(1, v)


class RewardTask(TaskBase):
    type: Literal["reward"] = "reward"
    missions: bool = True
    battle_pass: bool = True
    mail: bool = True

    def any(self) -> bool:
        return self.missions or self.battle_pass or self.mail


class EnkephalinTask(TaskBase):
    type: Literal["enkephalin"] = "enkephalin"
    lunacy_times: int = Field(default=2, ge=0, le=3)
    dr_grandet: bool = False


class MirrorTask(TaskBase):
    type: Literal["mirror"] = "mirror"
    count: int = Field(default=1, ge=0)
    infinite: bool = False
    # 0 关，1 仅本次运行 AALC 期间有效（重启后清零），2 永久
    hard_mirror: int = 0
    no_weekly_bonuses: int = 0
    hard_single_bonuses: bool = False
    save_rewards: bool = False
    floor_3_exit: bool = False
    select_event_pack: bool = False
    skip_event_pack: bool = False
    not_skip_whitegossypium: bool = False
    fight_to_last_man: bool = False

    @field_validator("hard_mirror", "no_weekly_bonuses", mode="before")
    @classmethod
    def _session_flag(cls, v) -> int:
        return min(2, max(0, int(v or 0)))


TaskItem = Annotated[
    Union[DailyTask, RewardTask, EnkephalinTask, MirrorTask],
    Field(discriminator="type"),
]

TASK_CLASSES: dict[str, type[TaskBase]] = {
    "daily": DailyTask,
    "reward": RewardTask,
    "enkephalin": EnkephalinTask,
    "mirror": MirrorTask,
}


class AfterCompletion(BaseModel):
    actions: list[str] = Field(default_factory=list)
    power_action: str = "none"

    @field_validator("actions", mode="before")
    @classmethod
    def _plain_actions(cls, v) -> list[str]:
        return serialize_after_actions(v)

    @field_validator("power_action", mode="before")
    @classmethod
    def _plain_power(cls, v) -> str:
        return serialize_power_action(v)

    def normalized(self) -> tuple[list[str], str]:
        return normalize_after_completion_config(self.actions, self.power_action)


def default_task_queue() -> list[TaskBase]:
    return [cls(enabled=False) for cls in TASK_CLASSES.values()]


def new_task(task_type: str) -> TaskBase:
    return TASK_CLASSES[task_type]()


def copy_task(task: TaskBase) -> TaskBase:
    return task.model_copy(deep=True, update={"id": new_task_id()})


def start_session(config) -> None:
    reset_session_flags(config.task_queue)


def dump_for_disk(config) -> dict:
    # 仅本次的值（1）只留在内存里：别的进程读 config.yaml 时不会把它当成用户设置
    data = config.model_dump()
    tasks = [task.model_copy() for task in config.task_queue]
    reset_session_flags(tasks)
    data["task_queue"] = [task.model_dump() for task in tasks]
    return data


def reset_session_flags(tasks: list[TaskBase]) -> None:
    for task in tasks:
        if isinstance(task, MirrorTask):
            if task.hard_mirror == 1:
                task.hard_mirror = 0
            if task.no_weekly_bonuses == 1:
                task.no_weekly_bonuses = 0
