import hashlib
import os
import shutil
from contextlib import chdir
from pathlib import Path
from unittest.mock import Mock
from zipfile import ZipFile

import pytest

from module.update.check_update import save_pending_update
from updater import UpdateCancelled, UpdateManifestError, Updater


def test_extract_retry_discards_partial_files_even_in_apply_mode(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    installer = Updater("AALC.zip", ask_retry=Mock(return_value=True))
    extracted = Path(installer.extract_folder_path)
    manifest = Path(installer.changes_file_path)
    with ZipFile(installer.download_file_path, "w") as archive:
        archive.writestr("AALC/AALC.exe", b"new")

    unpack = shutil.unpack_archive

    def interrupted_unpack(source, destination):
        extracted.mkdir()
        (extracted / "partial").touch()
        manifest.touch()
        monkeypatch.setattr(shutil, "unpack_archive", unpack)
        raise shutil.ReadError("interrupted")

    monkeypatch.setattr(shutil, "unpack_archive", interrupted_unpack)
    installer._prepare_update_payload(apply_mode=True)

    installer.ask_retry.assert_called_once()
    assert (extracted / "AALC.exe").read_bytes() == b"new"
    assert not (extracted / "partial").exists()
    assert not manifest.exists()


@pytest.mark.parametrize("retry", [True, False])
def test_full_copy_replaces_images_only_on_success(tmp_path, retry):
    # 目标路径被同名文件占用，使 copytree 真实发生部分复制失败。
    blocker = tmp_path / "blocked"
    blocker.touch()
    images = tmp_path / "assets/images"
    images.mkdir(parents=True)
    (images / "old.png").write_bytes(b"original")

    def resolve_conflict(message, error):
        blocker.unlink()
        return retry

    with chdir(tmp_path):
        installer = Updater("AALC.zip", ask_retry=resolve_conflict)
        extracted = Path(installer.extract_folder_path)
        (extracted / "blocked").mkdir(parents=True)
        (extracted / "assets/images").mkdir(parents=True)
        (extracted / "assets/images/new.png").write_bytes(b"new")
        if retry:
            installer.cover_folder()
            assert blocker.is_dir()
            assert list(images.iterdir()) == [images / "new.png"]
        else:
            with pytest.raises(UpdateCancelled):
                installer.cover_folder()
            assert list(images.iterdir()) == [images / "old.png"]
            assert (images / "old.png").read_bytes() == b"original"


def test_incomplete_delta_is_rejected_before_deletion(tmp_path):
    with chdir(tmp_path):
        installer = Updater("AALC.zip")
        Path(installer.changes_file_path).write_text(
            '{"deleted":["old.dll"],"modified":["AALC/AALC.exe"]}', encoding="utf-8"
        )
        with pytest.raises(UpdateManifestError, match="AALC.exe"):
            installer.validate_update_payload()


def test_downloaded_archive_is_bound_to_its_record(tmp_path):
    with chdir(tmp_path):
        installer = Updater("AALC_1.7.0.zip")
        archive = Path(installer.download_file_path)
        with ZipFile(archive, "w") as package:
            package.writestr("AALC/AALC.exe", b"new")
            package.writestr("AALC/assets/config/version.txt", "V1.7.0")
        digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        save_pending_update(archive.name, "V1.7.0", digest)
        installer._check_cached_package()
        installer.extract_file()
        installer.validate_update_payload()
        archive.write_bytes(b"changed")
        with pytest.raises(UpdateManifestError, match="校验失败"):
            installer._check_cached_package()


@pytest.mark.parametrize("stage", ["extract", "copy"])
def test_cancel_keeps_package_and_skips_restart(tmp_path, monkeypatch, stage):
    monkeypatch.chdir(tmp_path)
    installer = Updater("AALC.zip", ask_retry=Mock(return_value=False))
    archive = Path(installer.download_file_path)
    archive.touch()
    if stage == "copy":
        with ZipFile(archive, "w") as package:
            package.writestr("AALC/AALC.exe", b"new")
        monkeypatch.setattr(shutil, "copytree", Mock(side_effect=PermissionError("locked")))
    monkeypatch.setattr(installer, "terminate_processes", Mock())
    restart = Mock()
    monkeypatch.setattr(os, "startfile", restart, raising=False)

    with pytest.raises(UpdateCancelled):
        installer.run()

    installer.ask_retry.assert_called_once()
    assert archive.is_file()
    assert installer.terminate_processes.call_count == (1 if stage == "copy" else 0)
    restart.assert_not_called()


def test_hard_failure_clears_pending_marker_and_keeps_package(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    installer = Updater("AALC.zip", ask_retry=Mock(return_value=False))
    archive = Path(installer.download_file_path)
    with ZipFile(archive, "w") as package:
        package.writestr("AALC/AALC.exe", b"new")
        package.writestr("changes.json", '{"modified": ["../escape.dll"]}')
    marker = Path(installer.pending_update_file_path)
    marker.write_text('{"file_name": "AALC.zip", "version": "V9.9.9"}', encoding="utf-8")

    with pytest.raises(UpdateManifestError):
        installer.run()

    assert archive.is_file()
    assert not marker.exists()


def test_incremental_update_retries_locked_file(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    installer = Updater("AALC.zip", ask_retry=Mock(return_value=True))
    extracted = Path(installer.extract_folder_path)
    extracted.mkdir(parents=True)
    (extracted / "app.bin").write_bytes(b"new-bytes")
    Path(installer.changes_file_path).write_text('{"modified": ["app.bin"]}', encoding="utf-8")
    installer.validate_update_payload()

    real_copy2 = shutil.copy2
    calls = {"n": 0}

    def flaky_copy2(src, dst):
        calls["n"] += 1
        if calls["n"] == 1:
            raise PermissionError("locked")
        return real_copy2(src, dst)

    monkeypatch.setattr(shutil, "copy2", flaky_copy2)
    installer.cover_folder()

    installer.ask_retry.assert_called_once()
    assert (tmp_path / "app.bin").read_bytes() == b"new-bytes"
