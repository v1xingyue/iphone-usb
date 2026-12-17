import os

from iphone_usb.disk import audit


def test_includes_trash_and_reports_logical_and_allocated_sizes(tmp_path):
    trash = tmp_path / ".Trashes"
    trash.mkdir()
    payload = trash / "example"
    payload.write_bytes(b"hello")
    result = audit(tmp_path)
    assert result["entries"][".Trashes"]["bytes"] == 5
    assert result["entries"][".Trashes"]["files"] == 1
    expected = (os.lstat(trash).st_blocks + os.lstat(payload).st_blocks) * 512
    assert result["allocated_bytes"] == expected
    assert result["complete"]


def test_does_not_follow_symlinks_outside_root(tmp_path):
    root = tmp_path / "disk"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "large").write_bytes(b"x" * 10000)
    link = root / "external-link"
    link.symlink_to(outside, target_is_directory=True)
    result = audit(root)
    assert result["logical_bytes"] == os.lstat(link).st_size
    assert result["entries"]["external-link"]["files"] == 1
