import json

import pytest

from iphone_usb.status import Estimator, read_status, write_json


def sample(percent, elapsed=100, state="backing_up"):
    return {
        "state": state,
        "percent": percent,
        "elapsed_seconds": elapsed,
        "path": "/example/backup",
        "started": "example",
    }


def test_recent_eta_uses_progress_not_preparation_time():
    estimator = Estimator()
    estimator.enrich(sample(20, 1000), 100, now=100)
    result = estimator.enrich(sample(30, 1020), 120, now=120)
    assert result["remaining_seconds"] == 140
    assert result["estimated_completion_at"] == 260


def test_stalled_heartbeat_has_no_eta():
    estimator = Estimator()
    estimator.enrich(sample(20), 100, now=100)
    result = estimator.enrich(sample(20), 130, now=130)
    assert result["remaining_seconds"] is None


@pytest.mark.parametrize("state", ["failed", "cancelled", "verifying", "preparing"])
def test_non_transfer_states_do_not_predict(state):
    result = Estimator().enrich(sample(50, state=state), 100, now=100)
    assert result["remaining_seconds"] is None


def test_stale_status_does_not_promise_a_completion_time():
    result = Estimator().enrich(sample(50), 100, now=200)
    assert result["age_seconds"] == 100
    assert result["remaining_seconds"] is None


def test_reloading_a_measurement_does_not_move_eta():
    estimator = Estimator()
    first = estimator.enrich(sample(50), 100, now=100)
    second = estimator.enrich(sample(50), 100, now=110)
    assert first["estimated_completion_at"] == second["estimated_completion_at"]


def test_new_run_discards_previous_speed():
    estimator = Estimator()
    estimator.enrich(sample(80), 100, now=100)
    new = sample(10)
    new["started"] = "new-run"
    result = estimator.enrich(new, 120, now=120)
    assert result["remaining_seconds"] == 900


def test_status_is_replaced_and_can_read_directory(tmp_path):
    path = tmp_path / "backup-run-status.json"
    write_json(path, sample(10))
    write_json(path, sample(20))
    assert read_status(tmp_path)["percent"] == 20
    assert list(tmp_path.iterdir()) == [path]
    assert json.loads(path.read_text())["percent"] == 20


def test_status_does_not_recreate_a_disconnected_destination(tmp_path):
    missing = tmp_path / "unmounted-disk"
    with pytest.raises(FileNotFoundError):
        write_json(missing / "status.json", {})
    assert not missing.exists()
