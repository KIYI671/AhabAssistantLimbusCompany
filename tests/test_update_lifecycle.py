"""更新下载和任务收尾测试。仅使用本地文件与回环 HTTP，不访问外网。"""

import sys
import threading
from contextlib import chdir
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

import pytest
import requests

from module import system_actions
from module.resource_sync import (
    ResourceCheckResult,
    ResourceCheckStatus,
    ResourceFileEntry,
    ResourceManifest,
    ResourcePackageEntry,
    ResourceSyncPlan,
    ResourceSyncService,
)
from module.resource_sync.source import ResourceSource
from module.system import power
from module.update import check_update, handoff


@pytest.fixture
def download(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    response = MagicMock(status_code=200, headers={"content-length": "6"})
    response.__enter__.return_value = response
    monkeypatch.setattr(requests, "get", Mock(return_value=response))
    target = tmp_path / "update_temp" / "AALC.7z"
    target.parent.mkdir()
    target.write_bytes(b"old")
    return response, target


@pytest.mark.parametrize("headers", [{"content-length": "6"}, {}, {"content-encoding": "gzip", "content-length": "9"}])
def test_publish_only_after_download_completes(download, headers):
    response, target = download
    response.headers = headers
    (target.parent / "AALC.7z.downloading").write_bytes(b"interrupted download")

    def chunks(chunk_size):
        yield b"abc"
        assert target.read_bytes() == b"old"
        assert len(list(target.parent.glob("*.downloading"))) == 1
        yield b"def"

    response.iter_content.side_effect = chunks
    complete = Mock()
    progress = Mock()
    check_update.update("https://example.org/AALC.7z", on_progress=progress, on_download_complete=complete)
    assert target.read_bytes() == b"abcdef"
    assert list(target.parent.iterdir()) == [target]
    complete.assert_called_once_with(target.name)
    if headers.get("content-length") == "6":
        progress.assert_called_with(100)
    else:
        progress.assert_not_called()


@pytest.mark.parametrize("failure", ["empty", "partial", "short", "invalid_length", "disconnect", "replace"])
def test_failed_download_preserves_previous_package(download, monkeypatch, failure):
    response, target = download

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
        monkeypatch.setattr(check_update.os, "replace", Mock(side_effect=PermissionError("locked")))
    complete = Mock()
    finished = Mock()
    check_update.update("https://example.org/AALC.7z", on_download_complete=complete, on_download_finished=finished)
    assert target.read_bytes() == b"old"
    assert list(target.parent.iterdir()) == [target]
    complete.assert_not_called()
    finished.assert_called_once_with()


@pytest.mark.parametrize("url", [None, "https://example.org/AALC.7z"])
def test_background_download_finishes_once(qapp, monkeypatch, download, url):
    from app.workers import update as worker

    response, target = download
    response.iter_content.return_value = [b"abcdef"]
    signals = Mock()
    monkeypatch.setattr(worker, "mediator", signals)
    thread = worker.start_update_thread(SimpleNamespace(get_assets_url=lambda: url))
    thread.join(timeout=3)
    assert thread.daemon and not thread.is_alive()
    signals.download_finished.emit.assert_called_once_with()
    if url:
        signals.update_progress.emit.assert_called_once_with(100)
        signals.download_complete.emit.assert_called_once_with(target.name)
    else:
        signals.download_complete.emit.assert_not_called()


def test_only_visible_update_check_triggers_download(qapp):
    from app.workers import update as worker

    parent = Mock()
    thread = Mock()
    worker.handle_update_status(parent, thread, check_update.UpdateStatus.UPDATE_AVAILABLE, show_update_dialog=False)
    parent.window().download_update.assert_not_called()
    worker.handle_update_status(parent, thread, check_update.UpdateStatus.UPDATE_AVAILABLE)
    parent.window().download_update.assert_called_once_with(thread)


@pytest.mark.parametrize(
    "actions,power_action,suspended,command_status,exiting",
    [
        ([], "shutdown", False, 0, True),
        (["exit_aalc"], "none", False, 0, True),
        (["exit_aalc"], "shutdown", True, 0, False),
        ([], "shutdown", False, 1, False),
        ([], "none", False, 0, False),
    ],
)
def test_only_effective_exit_actions_block_install(
    monkeypatch, actions, power_action, suspended, command_status, exiting
):
    monkeypatch.setattr(system_actions, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(power, "supports_power_actions", lambda: True)
    monkeypatch.setattr(power, "run_command", Mock(return_value=command_status))
    monkeypatch.setattr(system_actions, "_completion_actions_suspended", threading.Event())
    monkeypatch.setattr(system_actions, "_exit_pending", threading.Event())
    monkeypatch.setattr(system_actions, "_shutdown_block_until", 0.0)
    system_actions.suspend_completion_actions(suspended)
    system_actions.execute_after_completion(actions, power_action)
    assert system_actions.is_exit_pending() is exiting


def test_shutdown_exit_block_expires_after_window(monkeypatch):
    now = [100.0]
    monkeypatch.setattr(system_actions, "os", SimpleNamespace(name="nt"))
    monkeypatch.setattr(power, "supports_power_actions", lambda: True)
    monkeypatch.setattr(power, "run_command", Mock(return_value=0))
    monkeypatch.setattr(system_actions, "_completion_actions_suspended", threading.Event())
    monkeypatch.setattr(system_actions, "_exit_pending", threading.Event())
    monkeypatch.setattr(system_actions, "_shutdown_block_until", 0.0)
    monkeypatch.setattr(system_actions.time, "monotonic", lambda: now[0])

    system_actions.execute_after_completion([], "shutdown")
    assert system_actions.is_exit_pending() is True
    now[0] += system_actions._SHUTDOWN_BLOCK_SECONDS + 1.0
    assert system_actions.is_exit_pending() is False


def test_pending_update_persistence_and_version_check(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    pkg = tmp_path / "update_temp" / "AALC.7z"
    pkg.parent.mkdir()
    pkg.write_bytes(b"pkg")

    check_update.save_pending_update("AALC.7z", "V1.6.4")
    assert check_update.get_ready_pending_update(current_version="V1.6.3") == ("AALC.7z", "V1.6.4")

    # 当前版本已追平或高于标记版本时，自动清理过期标记并返回 None。
    assert check_update.get_ready_pending_update(current_version="V1.6.4") is None
    assert not (tmp_path / "update_temp" / "pending_update.json").exists()

    # 更新包缺失时自动清理标记。
    check_update.save_pending_update("AALC.7z", "V1.6.5")
    pkg.unlink()
    assert check_update.get_ready_pending_update(current_version="V1.6.4") is None
    assert not (tmp_path / "update_temp" / "pending_update.json").exists()


def test_post_update_release_note_pops_once_on_matching_version(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    note_file = tmp_path / "update_temp" / "release_note.json"

    check_update.save_release_note("V1.6.4", "<p>changelog</p>")
    # 尚未重启升级前不弹出且保留缓存。
    assert check_update.pop_release_note_for_current_version(current_version="V1.6.3") is None
    assert note_file.is_file()

    # 升级到对应版本后首次启动弹出一次并删除缓存。
    assert check_update.pop_release_note_for_current_version(current_version="V1.6.4") == ("V1.6.4", "<p>changelog</p>")
    assert not note_file.exists()
    assert check_update.pop_release_note_for_current_version(current_version="V1.6.4") is None

    # 跳版本（当前版本已高于缓存版本）直接清理不弹出。
    check_update.save_release_note("V1.6.4", "<p>old</p>")
    assert check_update.pop_release_note_for_current_version(current_version="V1.6.5") is None
    assert not note_file.exists()


def test_bad_cache_and_disabled_preview_do_not_block_startup(tmp_path):
    with chdir(tmp_path):
        cache = Path("update_temp")
        cache.mkdir()
        for name in ("pending_update.json", "release_note.json"):
            (cache / name).write_bytes(b"\xff")
        assert check_update.get_ready_pending_update("1.7.0") is None
        assert check_update.pop_release_note_for_current_version("1.7.0") is None
        (cache / "AALC.7z").write_bytes(b"beta")
        check_update.save_pending_update("AALC.7z", "V1.7.1-beta.2")
        assert check_update.get_ready_pending_update("1.7.0") is None
        assert not (cache / "pending_update.json").exists()


@pytest.fixture
def update_server(tmp_path):
    handler = partial(SimpleHTTPRequestHandler, directory=str(tmp_path))
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


def test_metadata_failure_preserves_previous_download(tmp_path, update_server):
    with chdir(tmp_path):
        url = f"{update_server}/AALC.7z"
        cache = Path("update_temp")
        cache.mkdir()
        (cache / "release_note.json.tmp").mkdir()
        Path("AALC.7z").write_bytes(b"first")
        ready = []
        check_update.update(url, version="V1.7.0", release_note_html="note", on_download_complete=ready.append)
        assert len(ready) == 1
        (cache / "pending_update.json.tmp").mkdir()
        Path("AALC.7z").write_bytes(b"second")
        check_update.update(url, version="V1.7.1", on_download_complete=ready.append)
        assert len(ready) == 1
        assert check_update.get_ready_pending_update("1.6.0") == (ready[0], "V1.7.0")
        assert (cache / ready[0]).read_bytes() == b"first"


def test_image_sync_cleanup_preserves_software_update(tmp_path, update_server):
    with chdir(tmp_path):
        check_update.save_pending_update("AALC.7z", "V1.7.0")
        check_update.save_release_note("V1.7.0", "note")
        Path("update_temp/AALC.7z").write_bytes(b"pkg")
        result = ResourceCheckResult(
            status=ResourceCheckStatus.UPDATE_AVAILABLE,
            source=ResourceSource("local", f"{update_server}/manifest.json"),
            remote_manifest=ResourceManifest(package=ResourcePackageEntry("missing.7z", "", 1, "7z")),
        )
        plan = ResourceSyncPlan(files_to_add=[ResourceFileEntry("image.png", "", 1)])
        with pytest.raises(requests.HTTPError):
            ResourceSyncService().apply_sync_plan(check_result=result, sync_plan=plan)
        assert check_update.get_ready_pending_update("1.6.0") == ("AALC.7z", "V1.7.0")
        assert check_update.pop_release_note_for_current_version("1.7.0") == ("V1.7.0", "note")


@pytest.mark.skipif(sys.platform != "win32", reason="Windows 打包更新器")
def test_update_handoff_defers_scheduled_starts_once(tmp_path):
    # 子进程也要取得启动锁，因此在父进程释放锁前不会退出。
    root = Path(__file__).resolve().parents[1]
    code = (
        f"import sys; sys.path.insert(0, {str(root)!r})\n"
        "from module.update.handoff import launch_guard, defer_if_installing\n"
        "with launch_guard(): assert defer_if_installing(['start', '--exit', '2'])"
    )
    with chdir(tmp_path):
        with handoff.launch_guard():
            child = handoff.launch_updater([sys.executable, "-c", code])
            assert handoff.defer_if_installing([])
            assert handoff.defer_if_installing(["start", "--exit", "1"])
            with pytest.raises(BlockingIOError):
                handoff.launch_updater([sys.executable, "-c", code])
        assert child.wait(timeout=20) == 0
        with handoff.launch_guard():
            assert not handoff.defer_if_installing([])
            assert handoff.take_deferred_starts() == [["start", "--exit", "1"], ["start", "--exit", "2"]]
            assert handoff.take_deferred_starts() == []
