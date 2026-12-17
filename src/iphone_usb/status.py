"""Atomic status files and deliberately approximate completion estimates."""

import json
import math
import os
import tempfile
import time
from collections import deque
from pathlib import Path
from threading import Lock

STATUS_NAME = "backup-run-status.json"


def write_json(path: Path, data: dict) -> None:
    """Replace the status atomically so dashboards never read half-written JSON."""
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as handle:
            temporary = Path(handle.name)
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


class Estimator:
    """Use recent measured progress; do not mistake a stalled heartbeat for progress."""

    def __init__(self):
        self.samples = deque(maxlen=180)
        self.identity = None
        self.lock = Lock()

    def enrich(self, status: dict, updated_at: float, now: float | None = None) -> dict:
        now = time.time() if now is None else now
        result = dict(status)
        age = max(0, now - updated_at)
        try:
            percent = float(status.get("percent", 0))
        except (TypeError, ValueError):
            percent = 0.0
        if not math.isfinite(percent):
            percent = 0.0
        percent = min(100.0, max(0.0, percent))
        result.update(percent=percent, updated_at=updated_at, age_seconds=round(age))
        seconds = None
        basis = "进度样本不足"
        with self.lock:
            identity = (status.get("path"), status.get("started"))
            if identity != self.identity or (self.samples and percent < self.samples[-1][1]):
                self.samples.clear()
                self.identity = identity
            if not self.samples or updated_at > self.samples[-1][0]:
                self.samples.append((updated_at, percent))
            while len(self.samples) > 2 and updated_at - self.samples[0][0] > 180:
                self.samples.popleft()
            if status.get("state") == "complete":
                seconds, basis = 0, "备份已完成，元数据校验通过"
            elif status.get("state") == "verifying":
                basis = "正在校验，完成时间暂无法估算"
            elif status.get("state") == "backing_up" and age <= 90 and percent < 100:
                if len(self.samples) >= 2 and updated_at - self.samples[0][0] >= 15:
                    dt = updated_at - self.samples[0][0]
                    dp = percent - self.samples[0][1]
                    if dp > 0:
                        seconds = (100 - percent) * dt / dp
                        basis = "按最近约 3 分钟的进度估算，速度变化会影响完成时间"
                    else:
                        basis = "最近进度未增长，暂无法估算"
                elif percent > 0 and status.get("elapsed_seconds", 0) > 0:
                    seconds = (100 - percent) * status["elapsed_seconds"] / percent
                    basis = "粗略估计：按整体平均进度计算，包含准备时间"
        result["remaining_seconds"] = round(seconds) if seconds is not None else None
        # Anchor to the measurement, so reloading stale progress cannot move the ETA indefinitely.
        result["estimated_completion_at"] = updated_at + seconds if seconds is not None else None
        result["estimate_basis"] = basis
        return result


def read_status(path: Path, estimator: Estimator | None = None) -> dict:
    if path.is_dir():
        path = path / STATUS_NAME
    # Compatibility with older scripts that rewrite their status in place.
    for attempt in range(3):
        try:
            with path.open() as handle:
                result = json.load(handle)
            if not isinstance(result, dict):
                raise ValueError("Status must be a JSON object")
            return (estimator or Estimator()).enrich(result, path.stat().st_mtime)
        except json.JSONDecodeError:
            if attempt == 2:
                raise
            time.sleep(0.05)
    raise ValueError("Cannot read backup status")
