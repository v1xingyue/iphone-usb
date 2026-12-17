"""Read-only file accounting, including hidden files and allocation overhead."""

import os
import shutil
import stat
import time
from pathlib import Path


def audit(path: Path, progress=None) -> dict:
    root = path.resolve(strict=True)
    if not root.is_dir():
        raise ValueError("请选择目录或已挂载的磁盘路径。")
    root_device = root.stat().st_dev
    started = time.monotonic()
    last = started
    rows = {}
    errors = []
    error_count = 0
    skipped_mounts = 0
    stack = []
    with os.scandir(root) as entries:
        for entry in entries:
            rows[entry.name] = {"bytes": 0, "allocated": 0, "files": 0, "dirs": 0}
            stack.append((entry.path, entry.name))
    while stack:
        current, group = stack.pop()
        try:
            info = os.lstat(current)
            if info.st_dev != root_device:
                skipped_mounts += 1
                continue
            row = rows[group]
            row["allocated"] += getattr(info, "st_blocks", 0) * 512
            if stat.S_ISDIR(info.st_mode):
                row["dirs"] += 1
                with os.scandir(current) as entries:
                    for entry in entries:
                        stack.append((entry.path, group))
            else:
                row["files"] += 1
                row["bytes"] += info.st_size
        except OSError as exc:
            error_count += 1
            if len(errors) < 100:
                errors.append({"path": str(current), "error": str(exc)})
        if progress and time.monotonic() - last >= 2:
            progress(rows)
            last = time.monotonic()
    usage = shutil.disk_usage(root)
    return {
        "root": str(root),
        "complete": error_count == 0,
        "entries": dict(sorted(rows.items(), key=lambda item: item[1]["allocated"], reverse=True)),
        "logical_bytes": sum(row["bytes"] for row in rows.values()),
        "allocated_bytes": sum(row["allocated"] for row in rows.values()),
        "volume_used_bytes": usage.used,
        "volume_free_bytes": usage.free,
        "error_count": error_count,
        "errors": errors,
        "skipped_mounts": skipped_mounts,
        "elapsed_seconds": round(time.monotonic() - started, 1),
        "note": "这是文件占用统计，不是硬件健康检测。统计期间删除或新增文件会影响结果。",
    }
