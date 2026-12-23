import os
import shutil
from pathlib import Path
from unittest.mock import Mock
from zipfile import ZipFile

import pytest

from updater import UpdateCancelled, Updater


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


def test_full_copy_can_retry_without_deleting_resources_again(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    installer = Updater("AALC.zip", ask_retry=Mock(return_value=True))
    remove = Mock()
    copy = Mock(side_effect=[shutil.Error("locked"), PermissionError("still locked"), None])
    monkeypatch.setattr(shutil, "rmtree", remove)
    monkeypatch.setattr(shutil, "copytree", copy)

    installer.cover_folder()

    remove.assert_called_once_with(installer.delete_folder_path)
    assert installer.ask_retry.call_count == 2
    assert copy.call_count == 3
    copy.assert_called_with(installer.extract_folder_path, installer.cover_folder_path, dirs_exist_ok=True)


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
