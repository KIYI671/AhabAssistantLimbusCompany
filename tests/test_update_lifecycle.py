"""用临时目录和模拟响应测试更新，禁止启动或关闭真实进程。"""

import os
from io import BytesIO
from pathlib import Path
from shutil import ReadError
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock
from zipfile import ZipFile

import pytest
import requests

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
from module.update import check_update
from updater import Updater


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
    thread = worker.start_update_thread(SimpleNamespace(get_assets_url=lambda: url, new_version="V9.0", content="note"))
    thread.join(timeout=3)
    assert thread.daemon and not thread.is_alive()
    signals.download_finished.emit.assert_called_once_with()
    if url:
        signals.update_progress.emit.assert_called_once_with(100)
        assert target.read_bytes() == b"abcdef"


def test_only_visible_update_check_triggers_download(qapp):
    from app.workers import update as worker

    parent = Mock()
    thread = Mock()
    worker.handle_update_status(parent, thread, check_update.UpdateStatus.UPDATE_AVAILABLE, show_update_dialog=False)
    parent.window().download_update.assert_not_called()
    worker.handle_update_status(parent, thread, check_update.UpdateStatus.UPDATE_AVAILABLE)
    parent.window().download_update.assert_called_once_with(thread)


def test_update_and_show_notes_once(download, monkeypatch):
    response, _ = download
    monkeypatch.setattr(check_update, "cfg", SimpleNamespace(version="V1.0"))
    package = BytesIO()
    with ZipFile(package, "w") as archive:
        archive.writestr("AALC/AALC.exe", b"new")
        archive.writestr("AALC/assets/images/new.png", b"image")
    response.headers = {}
    response.iter_content.return_value = [package.getvalue()]
    check_update.update("https://example.org/AALC.zip", version="V2.0", release_note_html="note")
    assert check_update.get_ready_pending_update() == ("AALC.zip", "V2.0")
    assert not check_update.pop_release_note_for_current_version()

    images = Path("assets/images")
    images.mkdir(parents=True)
    (images / "old.png").touch()
    installer = Updater("AALC.zip")
    monkeypatch.setattr(installer, "terminate_processes", Mock())
    restart = Mock()
    monkeypatch.setattr(os, "startfile", restart, raising=False)
    installer.run()
    restart.assert_called_once()
    assert Path("AALC.exe").read_bytes() == b"new"
    assert list(images.iterdir()) == [images / "new.png"]
    assert check_update.get_ready_pending_update() is None
    check_update.cfg.version = "V2.0"
    assert check_update.pop_release_note_for_current_version() == "note"
    assert not check_update.pop_release_note_for_current_version()


def test_corrupt_zip_stops_before_installation(download, monkeypatch):
    response, _ = download
    response.iter_content.return_value = [b"broken"]
    check_update.update("https://example.org/AALC.zip", version="V2.0")
    installer = Updater("AALC.zip")
    monkeypatch.setattr(installer, "terminate_processes", Mock())
    with pytest.raises(ReadError):
        installer.run()
    installer.terminate_processes.assert_not_called()


def test_copy_failure_keeps_images(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    installer = Updater("AALC.zip")
    Path("blocked").touch()
    Path(installer.extract_folder_path, "blocked").mkdir(parents=True)
    Path(installer.extract_folder_path, "assets/images").mkdir(parents=True)
    images = Path("assets/images")
    images.mkdir(parents=True)
    (images / "old.png").touch()
    with pytest.raises(OSError):
        installer.cover_folder()
    assert (images / "old.png").exists()


def test_image_sync_cleanup_preserves_software_update(download):
    response, target = download
    response.raise_for_status.side_effect = requests.HTTPError()
    result = ResourceCheckResult(
        status=ResourceCheckStatus.UPDATE_AVAILABLE,
        source=ResourceSource("local", "https://example.org/manifest.json"),
        remote_manifest=ResourceManifest(package=ResourcePackageEntry("missing.7z", "", 1, "7z")),
    )
    plan = ResourceSyncPlan(files_to_add=[ResourceFileEntry("image.png", "", 1)])
    with pytest.raises(requests.HTTPError):
        ResourceSyncService(session=Mock(get=Mock(return_value=response))).apply_sync_plan(check_result=result, sync_plan=plan)
    assert target.read_bytes() == b"old"
