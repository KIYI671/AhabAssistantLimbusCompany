from typing import Callable

from module.config.task_queue import TaskBase, copy_task, new_task


def task_title(task: TaskBase, type_name: Callable[[str], str]) -> str:
    return task.name or type_name(task.type)


class TaskQueue:
    """对任务列表的就地编辑操作，保持 cfg.config.task_queue 列表引用不变。"""

    def __init__(self, tasks: list[TaskBase], type_name: Callable[[str], str]):
        self.tasks = tasks
        self.type_name = type_name

    def title(self, task: TaskBase) -> str:
        return task_title(task, self.type_name)

    def find(self, task_id: str) -> TaskBase | None:
        return next((task for task in self.tasks if task.id == task_id), None)

    def add(self, task_type: str) -> TaskBase:
        task = new_task(task_type)
        self.tasks.append(task)
        return task

    def duplicate(self, task_id: str) -> TaskBase | None:
        source = self.find(task_id)
        if source is None:
            return None
        clone = copy_task(source)
        clone.name = self._copy_name(self.title(source))
        self.tasks.insert(self.tasks.index(source) + 1, clone)
        return clone

    def _copy_name(self, title: str) -> str:
        titles = {self.title(task) for task in self.tasks}
        n = 2
        while f"{title} ({n})" in titles:
            n += 1
        return f"{title} ({n})"

    def remove(self, task_id: str) -> str | None:
        task = self.find(task_id)
        if task is None:
            return None
        row = self.tasks.index(task)
        self.tasks.remove(task)
        if not self.tasks:
            return ""
        return self.tasks[min(row, len(self.tasks) - 1)].id

    def move(self, task_id: str, offset: int) -> bool:
        task = self.find(task_id)
        if task is None:
            return False
        row = self.tasks.index(task)
        target = row + offset
        if not 0 <= target < len(self.tasks):
            return False
        self.tasks.insert(target, self.tasks.pop(row))
        return True

    def rename(self, task_id: str, text: str) -> bool:
        task = self.find(task_id)
        if task is None:
            return False
        text = text.strip()
        name = None if not text or text == self.type_name(task.type) else text
        if name == task.name:
            return False
        task.name = name
        return True

    def toggle(self, task_id: str) -> bool:
        task = self.find(task_id)
        if task is None:
            return False
        task.enabled = not task.enabled
        return True

    def set_all_enabled(self, enabled: bool) -> bool:
        changed = False
        for task in self.tasks:
            if task.enabled != enabled:
                task.enabled = enabled
                changed = True
        return changed
