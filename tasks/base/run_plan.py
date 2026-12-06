from dataclasses import dataclass, field
from typing import Iterable, Mapping, Protocol, Sequence

from module.after_completion_types import autodaily_exit_to_after_completion_config
from module.config.task_queue import (
    TASK_TYPES,
    AfterCompletion,
    DailyTask,
    MirrorTask,
    TaskBase,
    copy_task,
    new_task,
    reset_session_flags,
)

LEGACY_SCHEDULE_IDS: tuple[str, ...] = ("autodaily", "autodaily2", "autodaily3", "autodaily4")


@dataclass(frozen=True)
class RunPlan:
    tasks: tuple[TaskBase, ...]
    after_completion: AfterCompletion | None = None
    source: str = "manual"

    @classmethod
    def from_queue(
        cls,
        queue: Iterable[TaskBase],
        after_completion: AfterCompletion | None = None,
        source: str = "manual",
    ) -> "RunPlan":
        tasks = tuple(task.model_copy(deep=True) for task in queue if task.enabled)
        if after_completion is not None:
            after_completion = after_completion.model_copy(deep=True)
        return cls(tasks, after_completion, source)

    def first(self, task_type: type[TaskBase]) -> TaskBase | None:
        return next((task for task in self.tasks if isinstance(task, task_type)), None)


@dataclass
class RunContext:
    finished_battle: str | None = None
    extra: dict = field(default_factory=dict)

    def take_finished_battle(self) -> str | None:
        value, self.finished_battle = self.finished_battle, None
        return value


def daily_times(task: DailyTask, finished_battle: str | None) -> tuple[int, int]:
    exp_times = task.exp_count - (1 if finished_battle == "EXP" else 0)
    thread_times = task.thread_count - (1 if finished_battle == "thread" else 0)
    return max(0, exp_times), max(0, thread_times)


def split_combat(times: int, max_times: int) -> list[int]:
    if times <= 0:
        return []
    max_times = max(1, max_times)
    batches = [max_times] * (times // max_times)
    if times % max_times:
        batches.append(times % max_times)
    return batches


def daily_team(task: DailyTask, kind: str, day) -> int:
    if getattr(task, f"{kind}_targeted"):
        return getattr(task, f"{kind}_team_{day}", task.team)
    return task.team


def is_hard_mirror(task: MirrorTask, auto_hard_mirror: bool, hard_mirror_chance: int) -> bool:
    return task.hard_mirror > 0 or (auto_hard_mirror and hard_mirror_chance > 0)


def mirror_times(task: MirrorTask, hard: bool) -> int:
    if task.save_rewards and hard:
        return 1
    if task.infinite:
        return 9999
    return task.count


def team_usable(fixed_team_use: bool, fixed_team_use_select: int, hard: bool) -> bool:
    if not fixed_team_use:
        return True
    return (fixed_team_use_select == 1 and not hard) or (fixed_team_use_select == 0 and hard)


def any_team_usable(teams: Sequence[tuple[bool, int]], hard: bool) -> bool:
    return any(team_usable(fixed, select, hard) for fixed, select in teams)


class TeamLike(Protocol):
    sinners_be_select: int
    fixed_team_use: bool
    fixed_team_use_select: int


@dataclass(frozen=True)
class Problem:
    kind: str
    team: int | None = None


def plan_problem(
    plan: RunPlan,
    selected_teams: Mapping[int, TeamLike],
    *,
    auto_hard_mirror: bool,
    hard_mirror_chance: int,
) -> Problem | None:
    if not plan.tasks:
        return Problem("no_tasks")
    mirror_tasks = [task for task in plan.tasks if isinstance(task, MirrorTask)]
    if not mirror_tasks:
        return None
    return team_problem(selected_teams) or difficulty_problem(
        mirror_tasks, selected_teams, auto_hard_mirror, hard_mirror_chance
    )


def team_problem(selected_teams: Mapping[int, TeamLike]) -> Problem | None:
    if not selected_teams:
        return Problem("no_team")
    for number, team in selected_teams.items():
        if team.sinners_be_select == 0:
            return Problem("team_without_sinners", number)
    return None


def difficulty_problem(
    mirror_tasks: list[MirrorTask],
    selected_teams: Mapping[int, TeamLike],
    auto_hard_mirror: bool,
    hard_mirror_chance: int,
) -> Problem | None:
    team_uses = [(team.fixed_team_use, team.fixed_team_use_select) for team in selected_teams.values()]
    for task in mirror_tasks:
        hard = is_hard_mirror(task, auto_hard_mirror, hard_mirror_chance)
        if not any_team_usable(team_uses, hard):
            return Problem("no_team_for_hard" if hard else "no_team_for_normal")
    return None


def with_type_flags(queue: Iterable[TaskBase], flags: Sequence[bool]) -> list[TaskBase]:
    """按旧版 4 类任务开关构造独立任务列表，同时清掉仅本次有效的 session 标志。"""
    padded = list(flags) + [False] * max(0, len(TASK_TYPES) - len(flags))
    enabled_by_type = dict(zip(TASK_TYPES, (bool(v) for v in padded)))
    result: list[TaskBase] = []
    present_types: set[str] = set()
    for task in queue:
        cloned = copy_task(task)
        cloned.enabled = enabled_by_type.get(cloned.type, False)
        result.append(cloned)
        present_types.add(cloned.type)
    for task_type in TASK_TYPES:
        if enabled_by_type[task_type] and task_type not in present_types:
            created = new_task(task_type)
            created.enabled = True
            result.append(created)
    reset_session_flags(result)
    return result


def plan_for_legacy_schedule(
    schedule_id: str,
    task_queue: Iterable[TaskBase],
    legacy_config,
) -> RunPlan | None:
    if schedule_id not in LEGACY_SCHEDULE_IDS:
        return None
    suffix = schedule_id.removeprefix("autodaily")
    flags = getattr(legacy_config, f"autodaily{suffix}_task", None)
    exit_setting = getattr(legacy_config, f"autodaily{suffix}_task_exit", None)
    if flags is None:
        return None
    tasks = with_type_flags(task_queue, flags)
    actions, power_action = autodaily_exit_to_after_completion_config(exit_setting or [])
    after = AfterCompletion(actions=list(actions), power_action=power_action)
    return RunPlan.from_queue(tasks, after, source=f"schedule:{schedule_id}")


def plan_for_request(
    request,
    task_queue: Iterable[TaskBase],
    legacy_config,
    once: AfterCompletion | None,
) -> tuple[RunPlan | None, str | None]:
    if request is not None and request.schedule_id:
        plan = plan_for_legacy_schedule(request.schedule_id, task_queue, legacy_config)
        if plan is None:
            return None, None
        return plan, request.schedule_id
    after = request.after_completion if request is not None else None
    if after is None:
        after = once
    return RunPlan.from_queue(task_queue, after, source="cli"), None
