"""更新下载和任务收尾测试，不连接网络、不执行系统命令。"""

import sys
import threading
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
import requests


@pytest.fixture(scope="module")
def update_modules():
    # 避免初始化用户配置、写盘线程以及 Windows 凭据接口。
    with pytest.MonkeyPatch.context() as patch:
        patch.setitem(sys.modules, "module.config", SimpleNamespace(cfg=Mock()))
        patch.setitem(sys.modules, "utils.utils", SimpleNamespace(decrypt_string=Mock()))
        from module import system_actions
        from module.update import check_update

        yield check_update, system_actions


@pytest.fixture
def download(update_modules, tmp_path, monkeypatch):
    update, _ = update_modules
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(update, "mediator", Mock())
    response = MagicMock(status_code=200, headers={"content-length": "6"})
    response.__enter__.return_value = response
    monkeypatch.setattr(requests, "get", Mock(return_value=response))
    target = tmp_path / "update_temp" / "AALC.7z"
    target.parent.mkdir()
    target.write_bytes(b"old")
    return update, response, target


@pytest.mark.parametrize("headers", [{"content-length": "6"}, {}, {"content-encoding": "gzip", "content-length": "9"}])
def test_publish_only_after_download_completes(download, headers):
    update, response, target = download
    response.headers = headers
    (target.parent / "AALC.7z.downloading").write_bytes(b"interrupted download")

    def chunks(chunk_size):
        yield b"abc"
        assert target.read_bytes() == b"old"
        assert len(list(target.parent.glob("*.downloading"))) == 1
        yield b"def"

    response.iter_content.side_effect = chunks
    update.update("https://example.org/AALC.7z")
    assert target.read_bytes() == b"abcdef"
    assert list(target.parent.iterdir()) == [target]
    update.mediator.download_complete.emit.assert_called_once_with(target.name)


@pytest.mark.parametrize("failure", ["empty", "partial", "short", "invalid_length", "disconnect", "replace"])
def test_failed_download_preserves_previous_package(download, monkeypatch, failure):
    update, response, target = download

    def chunks(chunk_size):
        if failure == "empty":
            return
        yield b"abc"
        if failure == "disconnect":
            raise requests.ConnectionError("disconnected")
        if failure != "short":
            yield b"def"

    response.iter_content.side_effect = chunks
    if failure == "partial":
        response.status_code = 206
    if failure == "invalid_length":
        response.headers = {"content-length": "invalid"}
    if failure == "replace":
        monkeypatch.setattr(update.os, "replace", Mock(side_effect=PermissionError("locked")))
    update.update("https://example.org/AALC.7z")
    assert target.read_bytes() == b"old"
    assert list(target.parent.iterdir()) == [target]
    update.mediator.download_complete.emit.assert_not_called()


def test_background_download_does_not_hold_process_open(download):
    update, _, _ = download
    done = threading.Event()
    update.mediator.download_finished.emit.side_effect = done.set
    workers = []

    def get_assets_url():
        workers.append(threading.current_thread())
        return None

    update.start_update_thread(SimpleNamespace(get_assets_url=get_assets_url))
    assert done.wait(3)
    assert workers[0].daemon
    update.mediator.download_finished.emit.assert_called_once_with()


@pytest.mark.parametrize(
    "actions,power,suspended,command_status,exiting",
    [
        ([], "shutdown", False, 0, True),
        (["exit_aalc"], "none", False, 0, True),
        (["exit_aalc"], "shutdown", True, 0, False),
        ([], "shutdown", False, 1, False),
        ([], "none", False, 0, False),
    ],
)
def test_only_effective_exit_actions_block_install(
    update_modules, monkeypatch, actions, power, suspended, command_status, exiting
):
    _, system = update_modules
    monkeypatch.setattr(system, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(system, "_run_command", Mock(return_value=command_status))
    monkeypatch.setattr(system, "_completion_actions_suspended", threading.Event())
    monkeypatch.setattr(system, "exit_requested", threading.Event())
    system.suspend_completion_actions(suspended)
    system.execute_after_completion(actions, power)
    assert system.exit_requested.is_set() is exiting
