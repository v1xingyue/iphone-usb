"""Expose a finished standard backup to Finder without copying its payload."""

import datetime as dt
import json
import sys
from pathlib import Path

from .backup import verify_backup
from .status import STATUS_NAME


def link_backup(source: Path, apply=False, destination: Path | None = None) -> dict:
    if sys.platform != "darwin" and destination is None:
        raise RuntimeError("Finder 目录链接仅支持 macOS。")
    source = source.resolve(strict=True)
    if (source / "Info.plist").is_file():
        source = source.parent
    status = source / STATUS_NAME
    if status.exists() and json.loads(status.read_text()).get("state") != "complete":
        raise ValueError("此备份尚未完成，不能注册到 Finder。")
    candidates = [p for p in source.iterdir() if p.is_dir() and (p / "Info.plist").is_file()]
    if not candidates:
        raise ValueError("目录内没有标准 iPhone 备份。")
    for candidate in candidates:
        verify_backup(candidate)
    destination = destination or Path.home() / "Library/Application Support/MobileSync/Backup"
    if destination.is_symlink() and destination.resolve() == source:
        return {"state": "already_linked", "source": str(source), "destination": str(destination)}
    if destination.exists() and not destination.is_symlink():
        raise ValueError("Finder 已有备份目录，未修改。请先妥善保存其中的备份。")
    result = {"state": "planned", "source": str(source), "destination": str(destination)}
    if apply:
        destination.parent.mkdir(parents=True, exist_ok=True)
        if destination.is_symlink():
            previous = destination.with_name(
                "Backup.previous-" + dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
            )
            destination.rename(previous)
            result["previous_link"] = str(previous)
        destination.symlink_to(source, target_is_directory=True)
        result["state"] = "linked"
    return result
