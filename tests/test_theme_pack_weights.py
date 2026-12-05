from __future__ import annotations

from pathlib import Path

import pytest
from ruamel.yaml import YAML

from module.config.theme_pack_weights import load_default_weights, read_theme_pack_weights
from module.game_data.theme_packs import theme_pack_candidates

LEGACY_EXAMPLE = Path(__file__).parent / "fixtures" / "legacy_theme_pack_list.yaml"


@pytest.fixture(scope="module")
def default() -> dict:
    return load_default_weights()


def test_default_config_lists_every_selectable_pack_by_game_id(default: dict) -> None:
    assert set(default["theme_pack_weights"]) == set(theme_pack_candidates("en"))


def test_untouched_legacy_config_migrates_to_the_new_defaults(default: dict) -> None:
    legacy = YAML(typ="safe").load(LEGACY_EXAMPLE.read_text(encoding="utf-8"))
    assert read_theme_pack_weights(legacy, default) == default


def test_legacy_weight_moves_to_every_pack_sharing_the_keyword(default: dict) -> None:
    migrated = read_theme_pack_weights({"theme_pack_list_hard": {"line": 7}}, default)
    weights = migrated["theme_pack_weights"]
    assert {theme_id: weights[theme_id] for theme_id in (1108, 1109, 1110, 1111, 1112, 1118)} == dict.fromkeys(
        (1108, 1109, 1110, 1111, 1112, 1118), 7
    )


def test_upstream_gluttony_keyword_maps_to_readvent(default: dict) -> None:
    migrated = read_theme_pack_weights({"theme_pack_list_hard_cn": {"暴食": 4}}, default)
    assert migrated["theme_pack_weights"][1031] == 4


@pytest.mark.parametrize(("section", "key"), [("theme_pack_list", "unknown"), ("theme_pack_list_cn", "未知")])
def test_legacy_unknown_entry_becomes_unknown_weight(default: dict, section: str, key: str) -> None:
    assert read_theme_pack_weights({section: {key: 3}}, default)["unknown_weight"] == 3


def test_changed_chinese_weight_wins_over_changed_english_weight(default: dict) -> None:
    legacy = {"theme_pack_list": {"forgot": 1}, "theme_pack_list_cn": {"遗忘": 2}}
    assert read_theme_pack_weights(legacy, default)["theme_pack_weights"][1001] == 2


def test_changed_english_weight_wins_over_untouched_chinese_weight(default: dict) -> None:
    untouched = default["theme_pack_weights"][1001]
    legacy = {"theme_pack_list": {"forgot": untouched + 5}, "theme_pack_list_cn": {"遗忘": untouched}}
    assert read_theme_pack_weights(legacy, default)["theme_pack_weights"][1001] == untouched + 5


def test_new_format_accepts_id_keys_as_numbers_or_digit_strings(default: dict) -> None:
    migrated = read_theme_pack_weights({"theme_pack_weights": {1001: 3, "1002": 4}}, default)
    assert (migrated["theme_pack_weights"][1001], migrated["theme_pack_weights"][1002]) == (3, 4)


def test_unknown_ids_and_keys_are_dropped_and_missing_ids_filled(default: dict) -> None:
    migrated = read_theme_pack_weights(
        {"theme_pack_weights": {9999: 1, 1501: 1, "abc": 1}, "theme_pack_list": {"not_a_pack": 1}, "extra": 1},
        default,
    )
    assert migrated == default


@pytest.mark.parametrize("value", ["3", 2.5, True, None, [1]])
def test_non_integer_weights_are_ignored(default: dict, value: object) -> None:
    migrated = read_theme_pack_weights(
        {"preferred_thresholds": value, "unknown_weight": value, "theme_pack_weights": {1001: value}}, default
    )
    assert migrated == default


def test_thresholds_and_unknown_weight_are_kept(default: dict) -> None:
    migrated = read_theme_pack_weights({"preferred_thresholds": 6, "unknown_weight": -9}, default)
    assert (migrated["preferred_thresholds"], migrated["unknown_weight"]) == (6, -9)


def test_new_format_value_wins_over_legacy_value_for_same_pack(default: dict) -> None:
    mixed = {"theme_pack_list_cn": {"遗忘": 2}, "theme_pack_weights": {1001: 8}}
    assert read_theme_pack_weights(mixed, default)["theme_pack_weights"][1001] == 8


@pytest.mark.parametrize(
    ("data", "expected"),
    [({"unknown_weight": -9, "theme_pack_list_cn": {"未知": 3}}, -9), ({"theme_pack_list_cn": {"遗忘": 3}}, -2)],
    ids=["explicit value wins", "team value kept"],
)
def test_legacy_sections_do_not_override_unknown_weight(default: dict, data: dict, expected: int) -> None:
    base = {**default, "unknown_weight": -2}

    assert read_theme_pack_weights(data, base)["unknown_weight"] == expected


def test_normalizing_onto_a_team_config_keeps_values_not_in_the_import(default: dict) -> None:
    team = read_theme_pack_weights({"theme_pack_weights": {1001: 9}}, default)
    imported = read_theme_pack_weights({"theme_pack_list": {"outcast": 5}}, team)
    assert (imported["theme_pack_weights"][1001], imported["theme_pack_weights"][1002]) == (9, 5)


def test_legacy_zero_weights_with_comments_survive_the_upgrade(default: dict) -> None:
    # 默认权重不是 0 的主题包，用户改成的 0 要保留；ruamel 把写作 0 的整数读成 ScalarInt
    legacy = YAML().load("theme_pack_list_cn:\n  无归属: 0 # 道中打击建议\n  未知: 0 # 没收录的主题包\n")

    migrated = read_theme_pack_weights(legacy, default)

    assert (default["theme_pack_weights"][1002], default["unknown_weight"]) != (0, 0)
    assert (migrated["theme_pack_weights"][1002], migrated["unknown_weight"]) == (0, 0)


def test_current_format_zero_values_are_read_from_yaml_text(default: dict) -> None:
    base = {**default, "preferred_thresholds": 3}
    current = YAML().load(
        "format_version: 2\n"
        "preferred_thresholds: 0 # 优选阈值\n"
        "unknown_weight: 0\n"
        "theme_pack_weights:\n"
        "  1002: 0 # 无归属\n"
    )

    loaded = read_theme_pack_weights(current, base)

    assert (loaded["preferred_thresholds"], loaded["unknown_weight"], loaded["theme_pack_weights"][1002]) == (0, 0, 0)


@pytest.mark.parametrize(("scalar", "weight"), [("true", "true"), ("&a true", "&b true")])
def test_boolean_in_yaml_is_not_read_as_weight(default: dict, scalar: str, weight: str) -> None:
    data = YAML().load(f"unknown_weight: {scalar}\ntheme_pack_weights:\n  1002: {weight}\n")
    assert read_theme_pack_weights(data, default) == default
