# coding: utf-8
"""分身写盘保留主桌面改动的回归测试。

此前用 _TWIN_PRESERVE_DISK_KEYS 单键补丁实现。整合 matchy 的三方合并方案后，
改为验证通用机制：分身写盘只写本进程改过的键，其他进程改过的键不被旧内存回退。
"""


def _disk_value(config):
    with open(config.config_path, "r", encoding="utf-8") as file:
        return config.yaml.load(file) or {}


def test_twin_write_preserves_disk_resolution(make_config) -> None:
    """分身启动时加载旧分辨率，运行期间主桌面改了新值；分身写盘不能回退它。"""
    twin = make_config()
    desktop = make_config()

    desktop.set_value("desktop_twin_resolution", "3840*2160")
    desktop.flush()
    # 分身只写自己的任务状态，不碰分辨率
    twin.set_value("hard_mirror_chance", 999)
    twin.flush()

    disk = _disk_value(twin)
    assert disk["desktop_twin_resolution"] == "3840*2160"
    assert disk["hard_mirror_chance"] == 999
    # 分身内存也采纳了新值，后续写盘不会再回退
    assert twin.get_value("desktop_twin_resolution") == "3840*2160"


def test_main_desktop_write_uses_memory_value(make_config) -> None:
    """主桌面正常写盘：自己改的值落盘，不被另一个进程内存里的旧值干扰。"""
    desktop = make_config()
    twin = make_config()

    twin.set_value("desktop_twin_resolution", "2560*1440")
    twin.flush()
    desktop.set_value("desktop_twin_resolution", "1920*1080")
    desktop.flush()

    assert _disk_value(desktop)["desktop_twin_resolution"] == "1920*1080"


def test_write_survives_missing_disk_file(make_config) -> None:
    """磁盘文件缺失时写入不应崩溃，用内存值重建。"""
    config = make_config()
    config.config_path.unlink()
    config.set_value("hard_mirror_chance", 999)
    config.flush()

    assert _disk_value(config)["hard_mirror_chance"] == 999
