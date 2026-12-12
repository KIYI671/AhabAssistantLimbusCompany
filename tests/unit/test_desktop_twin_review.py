# coding: utf-8
"""matchy review 低优先级项的回归测试：状态点主题配色 + 分辨率进 config。"""

import sys
import types


def test_twin_status_colors_differ_by_theme():
    from app.common.ui_config import get_twin_status_color

    for state in ("connected", "connecting", "idle"):
        light = get_twin_status_color(False, state)
        dark = get_twin_status_color(True, state)
        assert light.startswith("#") and dark.startswith("#")
        # 深色主题用提亮色，两套不能相同
        assert light != dark


def test_twin_status_colors_cover_all_states():
    from app.common.ui_config import TWIN_STATUS_COLORS

    for theme in ("dark", "light"):
        assert set(TWIN_STATUS_COLORS[theme]) >= {
            "connected", "connecting", "idle", "screen_bg", "screen_border"
        }


def test_current_resolution_reads_config(monkeypatch):
    import utils.desktop_twin_paths as paths

    values = {paths._RESOLUTION_KEY: "1920*1080"}
    fake_cfg = types.SimpleNamespace(
        get_value=lambda key, default=None: values.get(key, default),
        set_value=lambda key, value: values.__setitem__(key, value),
    )
    monkeypatch.setitem(sys.modules, "module.config", types.SimpleNamespace(cfg=fake_cfg))
    monkeypatch.setattr(paths, "_migrate_legacy_file", lambda: None)

    assert paths.current_resolution() == "1920*1080"
    assert paths.desktop_size() == (1920, 1080)


def test_set_resolution_writes_config(monkeypatch):
    import utils.desktop_twin_paths as paths

    values = {}
    fake_cfg = types.SimpleNamespace(
        get_value=lambda key, default=None: values.get(key, default),
        set_value=lambda key, value: values.__setitem__(key, value),
    )
    monkeypatch.setitem(sys.modules, "module.config", types.SimpleNamespace(cfg=fake_cfg))

    paths.set_resolution("1280*720")
    assert values[paths._RESOLUTION_KEY] == "1280*720"

    try:
        paths.set_resolution("999*999")
    except ValueError:
        pass
    else:
        raise AssertionError("非法分辨率应被拒绝")


def test_legacy_txt_migrates_once(monkeypatch, tmp_path):
    import utils.desktop_twin_paths as paths

    legacy = tmp_path / "desktop_twin_resolution.txt"
    legacy.write_text("1920*1080", encoding="utf-8")
    values = {}
    written = []
    fake_cfg = types.SimpleNamespace(
        set_value=lambda key, value: (values.__setitem__(key, value), written.append((key, value))),
    )
    monkeypatch.setitem(sys.modules, "module.config", types.SimpleNamespace(cfg=fake_cfg))
    monkeypatch.setitem(sys.modules, "module.logger", types.SimpleNamespace(log=types.SimpleNamespace(info=lambda *a: None, warning=lambda *a: None)))
    monkeypatch.setattr(paths, "_RESOLUTION_FILE", str(legacy))

    paths._migrate_legacy_file()
    assert values[paths._RESOLUTION_KEY] == "1920*1080"
    assert legacy.with_suffix(".txt.bak").exists()
    # 第二次不再迁移
    paths._migrate_legacy_file()
    assert len(written) == 1
