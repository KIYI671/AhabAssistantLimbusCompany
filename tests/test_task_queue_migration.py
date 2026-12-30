from __future__ import annotations

from pathlib import Path

import pytest
from ruamel.yaml import YAML

from module.config.config_typing import ConfigModel
from module.config.task_queue import MirrorTask, RewardTask
from module.config.task_queue_legacy import migrate_legacy_config

EXAMPLE_PATH = Path(__file__).resolve().parents[1] / "assets" / "config" / "config.example.yaml"


def migrated(**legacy) -> ConfigModel:
    old = YAML().load(EXAMPLE_PATH.read_text(encoding="utf-8"))
    del old["task_queue"]
    old.update(legacy)
    migrate_legacy_config(old)
    assert "re_claim_rewards" not in old
    return ConfigModel(**old)


def test_old_re_claim_becomes_reward_task_after_mirror_with_old_options() -> None:
    config = migrated(mirror=True, set_mirror_count=3, re_claim_rewards=True, claim_mail_rewards=False)

    *_, mirror, reward = config.task_queue
    assert isinstance(mirror, MirrorTask) and mirror.count == 3
    assert isinstance(reward, RewardTask)
    assert (reward.enabled, reward.missions, reward.battle_pass, reward.mail) == (True, True, True, False)
    assert "re_claim" not in MirrorTask.model_fields
    assert "re_claim_rewards" not in MirrorTask.model_fields


def test_re_claim_reward_task_only_runs_when_old_mirror_ran() -> None:
    config = migrated(mirror=False, re_claim_rewards=True)

    assert [(task.type, task.enabled) for task in config.task_queue[-2:]] == [("mirror", False), ("reward", False)]


@pytest.mark.parametrize(
    "legacy",
    [
        {"mirror": True, "re_claim_rewards": False},
        {
            "mirror": True,
            "re_claim_rewards": True,
            "claim_mission_rewards": False,
            "claim_battle_pass_rewards": False,
            "claim_mail_rewards": False,
        },
    ],
    ids=["re_claim_off", "nothing_to_claim"],
)
def test_no_extra_reward_task_without_something_to_re_claim(legacy: dict) -> None:
    config = migrated(**legacy)

    assert [task.type for task in config.task_queue] == ["daily", "reward", "enkephalin", "mirror"]
