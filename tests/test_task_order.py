import shutil
from pathlib import Path
from threading import RLock

from ruamel.yaml import YAML


def test_repeated_tasks_keep_their_settings_after_reorder_and_reload(tmp_path, monkeypatch):
    # 导入 module.config 会自动读写工作目录下的配置，隔离用户文件。
    shutil.copytree(Path(__file__).parents[1] / "assets/config", tmp_path / "assets/config")
    monkeypatch.chdir(tmp_path)
    from module.config.task_queue import TaskQueue, load_task_queue

    defaults = YAML().load(Path("assets/config/config.example.yaml"))
    model = load_task_queue(defaults, {"task_order": [], "task_settings": {}})
    queue = TaskQueue(model, RLock(), lambda: None)
    first = queue.add("daily_task")
    reward = queue.add("get_reward")
    second = queue.add("daily_task")
    model.set_EXP_count = 2
    queue.options(second)["set_EXP_count"] = 5
    queue.set_enabled(first, True)
    queue.set_enabled(second, True)
    queue.reorder([second, reward, first])

    restored = load_task_queue(defaults, model.model_dump())
    queue = TaskQueue(restored, RLock(), lambda: None)
    assert queue.selected() == [second, first]
    assert queue.options(second)["set_EXP_count"] == 5
    assert restored.set_EXP_count == 2

    queue.remove(second)
    saved = load_task_queue(defaults, restored.model_dump())
    assert saved.task_order == [reward, first]
    assert second not in saved.task_settings
