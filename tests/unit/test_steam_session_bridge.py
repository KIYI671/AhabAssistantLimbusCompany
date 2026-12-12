# coding: utf-8
"""Steam 会话对象桥接的基础行为测试（不需要 Steam 运行）。"""
import os
import uuid

import pytest

pytestmark = pytest.mark.skipif(os.name != "nt", reason="Windows NT 对象管理器 API")


def test_session_directory_format():
    from utils.steam_session_bridge import session_directory

    assert session_directory(7) == r"\Sessions\7\BaseNamedObjects"


def test_list_objects_reads_current_session():
    from utils.steam_session_bridge import list_objects, my_session_id, session_directory

    names = list_objects(session_directory(my_session_id()))
    assert names
    assert all(isinstance(name, str) for name in names)


def test_symbolic_link_is_temporary():
    from utils.steam_session_bridge import (
        STATUS_SUCCESS,
        _NtClose,
        create_symbolic_link,
        list_objects,
        my_session_id,
        session_directory,
    )

    name = "AALC_TestLink_" + uuid.uuid4().hex[:8]
    directory = session_directory(my_session_id())
    status, handle = create_symbolic_link(
        rf"{directory}\{name}", rf"{directory}\DoesNotNeedToExist"
    )
    assert status == STATUS_SUCCESS
    try:
        assert name.casefold() in {item.casefold() for item in list_objects(directory)}
    finally:
        _NtClose(handle)
    assert name.casefold() not in {item.casefold() for item in list_objects(directory)}


def test_normal_user_token_is_created_and_closable():
    """降权令牌链路：拿到句柄就能创建/关闭，非管理员下允许返回 None。"""
    from utils.steam_session_bridge import _CloseHandle, _create_normal_user_token

    token = _create_normal_user_token()
    if token is not None:
        assert _CloseHandle(token)


def test_try_bridged_launch_skips_main_desktop():
    from utils.steam_session_bridge import try_bridged_launch

    assert try_bridged_launch("does-not-matter.exe") is None


def test_find_game_executable_ignores_bad_configured_path():
    """配置里的默认 C 盘路径不存在时，仍能从 Steam 库定位真实游戏。"""
    from utils.steam_session_bridge import find_game_executable

    found = find_game_executable(
        r"C:/Program Files (x86)/Steam/steamapps/common/Limbus Company/LimbusCompany.exe"
    )
    assert found is not None
    assert os.path.isfile(found)
    assert os.path.basename(found).lower() == "limbuscompany.exe"
    assert os.path.isdir(os.path.join(os.path.dirname(found), "LimbusCompany_Data"))
