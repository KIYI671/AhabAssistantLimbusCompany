from __future__ import annotations

from pathlib import Path

from module.config import cfg, theme_list

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_global_config_instances_stay_out_of_the_checkout() -> None:
    paths = [
        cfg.config_path,
        cfg.backup_path,
        theme_list.theme_pack_list_path,
        theme_list.theme_pack_weight_path,
        theme_list.backup_path,
    ]

    assert [str(path) for path in paths if REPO_ROOT in Path(path).resolve().parents] == []
