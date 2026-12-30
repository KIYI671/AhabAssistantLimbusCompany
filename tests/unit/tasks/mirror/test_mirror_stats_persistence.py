from module.config import cfg
from module.config.config import Config
from tasks.mirror.mirror import Mirror


def _make_mirror(start_count: int = 5, hard: bool = False) -> Mirror:
    mirror = Mirror.__new__(Mirror)
    mirror.theme_pack_timing_start_count = start_count
    mirror.team_order = 1
    mirror.team_number = 1
    mirror.hard_reward_eligible = hard
    return mirror


def test_record_mirror_completion_persists_immediately():
    team = cfg.config.teams["1"]
    orig_hard_count = team.mirror_hard_count
    orig_hard_time = list(team.total_mirror_time_hard)
    orig_normal_count = team.mirror_normal_count
    orig_normal_time = list(team.total_mirror_time_normal)

    try:
        mirror = _make_mirror(start_count=5, hard=False)
        mirror._record_mirror_completion(120.0)

        assert cfg.config.teams["1"].mirror_normal_count == orig_normal_count + 1

        reloaded = Config(config_path=cfg.config_path)
        reloaded.just_load_config()
        reloaded_team = reloaded.config.teams["1"]
        assert reloaded_team.mirror_normal_count == orig_normal_count + 1
        assert len(reloaded_team.total_mirror_time_normal) == 3
        assert reloaded_team.total_mirror_time_normal[0] > 0.0
    finally:
        team.mirror_hard_count = orig_hard_count
        team.total_mirror_time_hard = orig_hard_time
        team.mirror_normal_count = orig_normal_count
        team.total_mirror_time_normal = orig_normal_time
        cfg.save(instant=True)


def test_record_mirror_completion_skips_incomplete_run(monkeypatch):
    save_calls = []
    monkeypatch.setattr(cfg, "save", lambda instant=False: save_calls.append(instant))

    team = cfg.config.teams["1"]
    before_count = team.mirror_normal_count

    mirror = _make_mirror(start_count=4, hard=False)
    mirror._record_mirror_completion(120.0)

    assert team.mirror_normal_count == before_count
    assert save_calls == []
