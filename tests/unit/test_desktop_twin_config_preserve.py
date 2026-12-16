# coding: utf-8
"""分身写盘保留主桌面专属键的回归测试（分辨率不被旧内存回退）。"""
import threading
import types

from ruamel.yaml import YAML

from module.config.config import Config


def _make_config(tmp_path, monkeypatch, *, in_twin):
    """绕过单例 __init__ 的写盘线程，造一个只带必要属性的 Config。"""
    config = object.__new__(Config)
    config._lock = threading.RLock()
    config.yaml = YAML()
    config.example_path = tmp_path / "config.example.yaml"
    config.config_path = tmp_path / "config.yaml"
    config.backup_path = tmp_path / "config_backup"

    # 内存快照：分身启动时加载的旧分辨率 A。
    config.config = types.SimpleNamespace(
        model_dump=lambda: {
            "desktop_twin_resolution": "2560*1440",
            "total_mirror_time_hard": 999,
        }
    )

    # example.yaml：默认值来源（写盘时会把快照覆盖进去）。
    config.example_path.write_text(
        "desktop_twin_resolution: 1920*1080\ntotal_mirror_time_hard: 0\n",
        encoding="utf-8",
    )
    # 磁盘现状：主桌面刚把分辨率改成 B。
    config.config_path.write_text(
        "desktop_twin_resolution: 3840*2160\ntotal_mirror_time_hard: 0\n",
        encoding="utf-8",
    )

    import module.config.config as config_module

    monkeypatch.setattr(config_module, "_in_desktop_twin", lambda: in_twin)
    return config


def _read_disk(config):
    with open(config.config_path, "r", encoding="utf-8") as file:
        return config.yaml.load(file) or {}


def test_twin_write_preserves_disk_resolution(tmp_path, monkeypatch):
    """分身写盘时保留磁盘上的新分辨率，不用启动时的旧值回退。"""
    config = _make_config(tmp_path, monkeypatch, in_twin=True)
    config._save_config()
    disk = _read_disk(config)
    assert disk["desktop_twin_resolution"] == "3840*2160"
    # 分身该写的任务状态仍正常落盘。
    assert disk["total_mirror_time_hard"] == 999


def test_main_desktop_write_uses_memory_resolution(tmp_path, monkeypatch):
    """主桌面写盘不受影响，用内存值覆盖磁盘。"""
    config = _make_config(tmp_path, monkeypatch, in_twin=False)
    config._save_config()
    disk = _read_disk(config)
    assert disk["desktop_twin_resolution"] == "2560*1440"
    assert disk["total_mirror_time_hard"] == 999


def test_twin_write_survives_missing_disk_file(tmp_path, monkeypatch):
    """磁盘文件缺失时读盘失败不应让分身写盘崩溃，沿用内存值。"""
    config = _make_config(tmp_path, monkeypatch, in_twin=True)
    config.config_path.unlink()
    config._save_config()
    disk = _read_disk(config)
    assert disk["desktop_twin_resolution"] == "2560*1440"
    assert disk["total_mirror_time_hard"] == 999
