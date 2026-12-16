# coding: utf-8
"""桌面分身退出后配置同步的回归测试。"""

import sys
import types

from utils.desktop_twin_config_sync import reload_config_from_disk


def _install_fake_cfg(monkeypatch, *, load_error=None, save_error=None):
    calls = []

    def load():
        calls.append("load")
        if load_error:
            raise load_error

    def save(instant=False):
        calls.append(("save", instant))
        if save_error:
            raise save_error

    fake_cfg = types.SimpleNamespace(just_load_config=load, save=save)
    monkeypatch.setitem(sys.modules, "module.config", types.SimpleNamespace(cfg=fake_cfg))
    return calls


def test_reload_loads_then_flushes(monkeypatch):
    calls = _install_fake_cfg(monkeypatch)
    assert reload_config_from_disk() is True
    # 必须先从磁盘读回分身统计，再立即写盘固化。
    assert calls == ["load", ("save", True)]


def test_reload_swallows_load_error(monkeypatch):
    calls = _install_fake_cfg(monkeypatch, load_error=RuntimeError("disk busy"))
    assert reload_config_from_disk() is False
    assert calls == ["load"]  # 加载失败就不该写盘


def test_reload_swallows_save_error(monkeypatch):
    calls = _install_fake_cfg(monkeypatch, save_error=RuntimeError("disk full"))
    assert reload_config_from_disk() is False
    assert calls == ["load", ("save", True)]
