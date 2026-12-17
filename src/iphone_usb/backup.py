"""Full local backups using Apple's mobilebackup2 service."""

import asyncio
import contextlib
import datetime as dt
import fcntl
import hashlib
import json
import os
import plistlib
import shutil
import sqlite3
import tempfile
import time
from pathlib import Path

from .device import connect
from .status import STATUS_NAME, write_json


@contextlib.contextmanager
def device_lock(udid: str):
    """Avoid concurrent backups started by this CLI for the same device."""
    digest = hashlib.sha256(udid.encode()).hexdigest()[:24]
    path = Path(tempfile.gettempdir()) / f"iphone-usb-{os.getuid()}-{digest}.lock"
    with path.open("a") as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError("此设备已有本工具启动的备份任务。") from exc
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def verify_backup(path: Path) -> dict:
    """Check standard metadata, not a substitute for a test restore or payload hashes."""
    path = path.resolve(strict=True)
    run_status = path.parent / STATUS_NAME
    if run_status.exists():
        phase = json.loads(run_status.read_text()).get("state")
        if phase not in {"complete", "verifying"}:
            raise ValueError("备份任务尚未成功传输完毕，不能仅凭快照字段判定完成。")
    with (path / "Info.plist").open("rb") as handle:
        info = plistlib.load(handle)
    with (path / "Manifest.plist").open("rb") as handle:
        manifest = plistlib.load(handle)
    with (path / "Status.plist").open("rb") as handle:
        status = plistlib.load(handle)
    if status.get("SnapshotState") != "finished":
        raise ValueError("备份快照未完成。")
    if not (path / "Manifest.db").is_file():
        raise ValueError("缺少 Manifest.db。")
    encrypted = bool(manifest.get("IsEncrypted"))
    count = None
    if not encrypted:
        connection = sqlite3.connect((path / "Manifest.db").as_uri() + "?mode=ro", uri=True)
        try:
            check = connection.execute("PRAGMA quick_check").fetchone()[0]
            if check != "ok":
                raise ValueError(f"Manifest.db 校验失败：{check}")
            count = connection.execute("SELECT COUNT(*) FROM Files").fetchone()[0]
        finally:
            connection.close()
    return {
        "path": str(path),
        "encrypted": encrypted,
        "manifest_entries": count,
        "snapshot_state": status["SnapshotState"],
        "ios_version": info.get("Product Version"),
        "verification": "plist metadata only" if encrypted else "plist and manifest database",
        "note": "未执行实际恢复或逐个备份文件内容校验。加密数据库需要密码才能校验。",
    }


async def run_backup(output: Path, udid=None, unencrypted=False, progress=None) -> dict:
    from pymobiledevice3.services.mobilebackup2 import Mobilebackup2Service

    # Require an existing destination: a missing external mount must not silently fill the Mac.
    output = output.resolve(strict=True)
    if not output.is_dir():
        raise ValueError("备份目标必须是已存在的目录。")
    client = await connect(udid)
    state = None
    folder = None
    heartbeat = None
    started = time.monotonic()
    try:
        with device_lock(client.udid):
            settings = await client.get_value(domain="com.apple.mobile.backup")
            if "WillEncrypt" not in settings:
                raise RuntimeError("无法确认设备的备份加密设置，未开始备份。")
            encrypted = bool(settings["WillEncrypt"])
            if unencrypted and encrypted:
                raise RuntimeError("设备已启用备份加密；请先在 Finder 中输入原密码关闭加密。")
            usage = await client.get_value(domain="com.apple.disk_usage")
            # Use a conservative upper bound; refuse clearly insufficient destinations.
            capacity = usage.get("TotalDiskCapacity", 0)
            free = usage.get("AmountDataAvailable", 0)
            if capacity > free and shutil.disk_usage(output).free < capacity - free:
                raise RuntimeError("目标磁盘空间不足以容纳保守估算的完整备份，请先释放空间。")
            stamp = dt.datetime.now().strftime("%Y-%m-%d_%H-%M-%S-%f")
            folder = output / stamp
            folder.mkdir(exist_ok=False)
            destination_device = output.stat().st_dev
            state = {
                "state": "preparing",
                "path": str(folder),
                "started": dt.datetime.now().isoformat(),
                "percent": 0,
                "encrypted": encrypted,
                "elapsed_seconds": 0,
            }

            def record():
                if output.stat().st_dev != destination_device:
                    raise RuntimeError("目标磁盘连接发生变化，停止写入。")
                state["elapsed_seconds"] = round(time.monotonic() - started)
                write_json(folder / STATUS_NAME, state)

            record()
            print(f"备份位置：{folder}", flush=True)
            print(f'查看进度：iphone-usb monitor "{folder}" --open', flush=True)
            last = 0

            def on_progress(value):
                nonlocal last
                state.update(state="backing_up", percent=float(value))
                if time.monotonic() - last >= 5:
                    record()
                    if progress:
                        progress(state)
                    last = time.monotonic()

            async def tick():
                while True:
                    await asyncio.sleep(15)
                    record()

            async with Mobilebackup2Service(client) as service:
                heartbeat = asyncio.create_task(tick())
                backup_task = asyncio.create_task(
                    service.backup(
                        full=True, backup_directory=folder, progress_callback=on_progress
                    )
                )
                try:
                    done, _ = await asyncio.wait(
                        [backup_task, heartbeat], return_when=asyncio.FIRST_COMPLETED
                    )
                    if heartbeat in done:
                        await heartbeat  # Propagate disk disappearance / status-write failures.
                    await backup_task
                finally:
                    for task in (backup_task, heartbeat):
                        task.cancel()
                    for task in (backup_task, heartbeat):
                        with contextlib.suppress(asyncio.CancelledError, Exception):
                            await task
            state.update(state="verifying", percent=100)
            record()
            result = await asyncio.to_thread(verify_backup, folder / client.udid)
            state.update(
                state="complete",
                device_backup_path=str(folder / client.udid),
                verification=result,
                completed=dt.datetime.now().isoformat(),
            )
            record()
            return state
    except BaseException as exc:
        if state is not None and folder is not None:
            state.update(
                state="cancelled" if isinstance(exc, asyncio.CancelledError) else "failed",
                error=f"{type(exc).__name__}: {exc}",
            )
            with contextlib.suppress(OSError):
                state["elapsed_seconds"] = round(time.monotonic() - started)
                write_json(folder / STATUS_NAME, state)
        raise
    finally:
        await client.close()
