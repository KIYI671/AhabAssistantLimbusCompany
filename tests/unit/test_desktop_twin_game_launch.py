# coding: utf-8
"""桌面分身游戏启动的回归测试：桥接失败绝不回退 steam://。"""
import types

import pytest

pytestmark = pytest.mark.skipif(__import__("os").name != "nt", reason="Windows 会话/进程 API")


def _fake_game(tmp_path, monkeypatch, *, bridged_pid=None, bridge_error=None, exe_exists=True):
    """造一个绕过 __init__/单例的隔离 Game 实例，并打桩其启动依赖。"""
    from module.game_and_screen.game import Game

    game = object.__new__(Game)
    game.game_path = str(tmp_path / "LimbusCompany.exe")
    if exe_exists:
        (tmp_path / "LimbusCompany.exe").write_bytes(b"")
    game.game_url = "steam://rungameid/1973530"
    game.log = types.SimpleNamespace(
        info=lambda *_a, **_k: None,
        warning=lambda *_a, **_k: None,
        error=lambda *_a, **_k: None,
        debug=lambda *_a, **_k: None,
    )
    game.process_name = "LimbusCompany.exe"
    game.game_path_exists = True
    game.last_check_time = None
    game.check_in_short_time = 0
    game._twin_launch_confirmed = True  # 跳过 GUI 确认弹窗

    # 游戏"存活"检查：直接用 os.path.exists 判断，不做真实进程扫描。
    monkeypatch.setattr(game, "check_game_alive", lambda: False)

    # 分身环境 + 路径定位 + 桥接打桩。
    monkeypatch.setattr("utils.desktop_twin_env.in_desktop_twin", lambda: True)
    found = game.game_path if exe_exists else ""
    monkeypatch.setattr(
        "utils.steam_session_bridge.find_game_executable",
        lambda _p, log=None: found,
    )

    def _bridge(_exe, log=None):
        if bridge_error:
            raise bridge_error
        return bridged_pid

    monkeypatch.setattr("utils.steam_session_bridge.try_bridged_launch", _bridge)
    return game


def test_bridge_success_returns_without_steam_url(tmp_path, monkeypatch):
    """桥接成功时直接返回，不打开 steam://。"""
    called = []
    monkeypatch.setattr("webbrowser.open", lambda url: called.append(url))
    game = _fake_game(tmp_path, monkeypatch, bridged_pid=1234)

    assert game.start_game() is True
    assert called == []


def test_bridge_failure_never_falls_back_to_steam_url(tmp_path, monkeypatch):
    """桥接返回 None 时中止，绝不在分身内打开 steam:// 抢占主桌面 Steam。"""
    from module.my_error.my_error import withOutGameWinError

    called = []
    monkeypatch.setattr("webbrowser.open", lambda url: called.append(url))
    game = _fake_game(tmp_path, monkeypatch, bridged_pid=None)

    with pytest.raises(withOutGameWinError):
        game.start_game()
    assert called == []


def test_bridge_exception_never_falls_back_to_steam_url(tmp_path, monkeypatch):
    """桥接抛异常时同样中止，不回退 steam://。"""
    from module.my_error.my_error import withOutGameWinError

    called = []
    monkeypatch.setattr("webbrowser.open", lambda url: called.append(url))
    game = _fake_game(tmp_path, monkeypatch, bridge_error=RuntimeError("ntdll error"))

    with pytest.raises(withOutGameWinError):
        game.start_game()
    assert called == []


def test_missing_exe_never_opens_steam_url(tmp_path, monkeypatch):
    """定位不到游戏 exe 时也不打开 steam://，避免拉起新 Steam。"""
    from module.my_error.my_error import withOutGameWinError

    called = []
    monkeypatch.setattr("webbrowser.open", lambda url: called.append(url))
    game = _fake_game(tmp_path, monkeypatch, exe_exists=False)

    with pytest.raises(withOutGameWinError):
        game.start_game()
    assert called == []
