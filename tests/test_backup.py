import asyncio
import json
import plistlib
import shutil
import sqlite3

import pytest

from iphone_usb.backup import run_backup, verify_backup
from iphone_usb.finder import link_backup


@pytest.fixture
def completed_backup(tmp_path):
    root = tmp_path / "run"
    device = root / "example-device"
    device.mkdir(parents=True)
    for name, data in {
        "Info.plist": {"Product Version": "example"},
        "Manifest.plist": {"IsEncrypted": False},
        "Status.plist": {"SnapshotState": "finished"},
    }.items():
        with (device / name).open("wb") as handle:
            plistlib.dump(data, handle)
    with sqlite3.connect(device / "Manifest.db") as connection:
        connection.execute("CREATE TABLE Files (fileID TEXT)")
        connection.execute("INSERT INTO Files VALUES ('example-file')")
    return device


def test_verify_standard_metadata(completed_backup):
    result = verify_backup(completed_backup)
    assert result["encrypted"] is False
    assert result["manifest_entries"] == 1


def test_rejects_incomplete_snapshot(completed_backup):
    with (completed_backup / "Status.plist").open("wb") as handle:
        plistlib.dump({"SnapshotState": "in_progress"}, handle)
    with pytest.raises(ValueError, match="未完成"):
        verify_backup(completed_backup)


def test_rejects_corrupt_manifest_database(completed_backup):
    (completed_backup / "Manifest.db").write_bytes(b"not a database")
    with pytest.raises(sqlite3.DatabaseError):
        verify_backup(completed_backup)


def test_finder_link_preserves_old_broken_symlink(completed_backup, tmp_path):
    target = tmp_path / "MobileSync/Backup"
    target.parent.mkdir()
    target.symlink_to(tmp_path / "missing-old-disk")
    planned = link_backup(completed_backup.parent, destination=target)
    assert planned["state"] == "planned"
    assert target.is_symlink() and not target.exists()
    applied = link_backup(completed_backup.parent, apply=True, destination=target)
    assert applied["state"] == "linked"
    assert target.resolve() == completed_backup.parent
    assert (target.parent / applied["previous_link"]).is_symlink()


def test_finder_link_never_overwrites_existing_directory(completed_backup, tmp_path):
    target = tmp_path / "existing"
    target.mkdir()
    sentinel = target / "precious-backup"
    sentinel.write_text("preserve")
    with pytest.raises(ValueError, match="已有备份目录"):
        link_backup(completed_backup, apply=True, destination=target)
    assert sentinel.read_text() == "preserve"


def test_finder_rejects_running_backup_even_with_finished_plist(completed_backup, tmp_path):
    (completed_backup.parent / "backup-run-status.json").write_text('{"state":"backing_up"}')
    with pytest.raises(ValueError, match="尚未完成"):
        link_backup(completed_backup.parent, destination=tmp_path / "Backup")


def test_missing_destination_does_not_connect_or_create_files(tmp_path):
    target = tmp_path / "missing-external-disk"
    with pytest.raises(FileNotFoundError):
        asyncio.run(run_backup(target))
    assert not target.exists()


def test_unencrypted_request_does_not_change_existing_encryption(tmp_path, monkeypatch):
    class Client:
        udid = "example-device"
        closed = False

        async def get_value(self, domain):
            assert domain == "com.apple.mobile.backup"
            return {"WillEncrypt": True}

        async def close(self):
            self.closed = True

    client = Client()

    async def fake_connect(_udid):
        return client

    monkeypatch.setattr("iphone_usb.backup.connect", fake_connect)
    with pytest.raises(RuntimeError, match="已启用备份加密"):
        asyncio.run(run_backup(tmp_path, unencrypted=True))
    assert client.closed
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("fail", [False, True])
def test_backup_completion_requires_successful_transfer(
    completed_backup, tmp_path, monkeypatch, fail
):
    import pymobiledevice3.services.mobilebackup2 as mobilebackup

    class Client:
        udid = "example-device"

        async def get_value(self, domain):
            return {"WillEncrypt": False} if domain == "com.apple.mobile.backup" else {}

        async def close(self):
            pass

    async def fake_connect(_udid):
        return Client()

    class Service:
        def __init__(self, _client):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            pass

        async def backup(self, full, backup_directory, progress_callback):
            shutil.copytree(completed_backup, backup_directory / "example-device")
            progress_callback(42)
            if fail:
                raise RuntimeError("USB disconnected")
            progress_callback(100)

    monkeypatch.setattr("iphone_usb.backup.connect", fake_connect)
    monkeypatch.setattr(mobilebackup, "Mobilebackup2Service", Service)
    output = tmp_path / "output"
    output.mkdir()
    if fail:
        with pytest.raises(RuntimeError, match="USB disconnected"):
            asyncio.run(run_backup(output, unencrypted=True))
    else:
        result = asyncio.run(run_backup(output, unencrypted=True))
        assert result["state"] == "complete"
        assert result["verification"]["manifest_entries"] == 1
    run = next(output.iterdir())
    status = json.loads((run / "backup-run-status.json").read_text())
    assert status["state"] == ("failed" if fail else "complete")
    if fail:
        with pytest.raises(ValueError, match="尚未成功传输"):
            verify_backup(run / "example-device")
