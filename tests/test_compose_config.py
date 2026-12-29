"""Check the resolved Compose model and the historical run manifest."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

_REPO_ROOT = Path(__file__).resolve().parent.parent
_MANIFEST_PATH = _REPO_ROOT / "docs" / "run_manifest.json"
_OVERRIDES = {
    "TRANSIT_TOPIC": "custom.buses",
    "TRANSIT_INDEX": "custom-buses",
    "LINE_SPEED_INDEX": "custom-speed",
}


@pytest.fixture(scope="module")
def services():
    if not shutil.which("docker"):
        pytest.skip("Compose config requires the Docker CLI, no daemon needed")
    rendered = subprocess.check_output(
        ["docker", "compose", "--profile", "*", "config", "--format", "json"],
        cwd=_REPO_ROOT,
        env={**os.environ, **_OVERRIDES},
    )
    return json.loads(rendered)["services"]


def test_compose_forwards_topic_and_indices_to_all_streaming_and_dashboard_services(services):
    for name in (
        "setup",
        "bus-producer",
        "es-sink",
        "landing-sink",
        "spark-streaming",
        "dashboard",
    ):
        env = services[name]["environment"]
        for key, value in _OVERRIDES.items():
            assert env[key] == value, f"{name} must forward {key}"
    assert services["airflow-scheduler"]["environment"]["TRANSIT_TOPIC"] == "custom.buses"
    assert services["spark-streaming"]["environment"]["CHECKPOINT_DIR"].endswith(
        "/line_speed_v2/custom.buses"
    )


def test_dashboard_starts_api_and_api_can_run_alone(services):
    dashboard = services["dashboard"]
    api = services["api"]
    assert "dashboard" in dashboard["profiles"]
    assert set(dashboard["profiles"]) <= set(api["profiles"])
    assert "api" in api["profiles"]
    assert "api" in dashboard["depends_on"]
    assert "dashboard" not in api["depends_on"]


def test_compose_binds_all_published_host_ports_to_loopback(services):
    assert services["api"]["ports"]
    for name, service in services.items():
        for port in service.get("ports", []):
            assert port.get("host_ip") == "127.0.0.1", f"Check published ports for {name}"


def test_run_manifest_is_valid_and_totals_match_daily_rows():
    """Verify docs/run_manifest.json records 60 ordered lines and exact daily sums == 28,337."""
    manifest = json.loads(_MANIFEST_PATH.read_text(encoding="utf-8"))

    line_refs = manifest["batch_line_refs"]
    assert len(line_refs) == 60
    assert len(set(line_refs)) == 60
    assert manifest["batch_line_refs_env"] == ",".join(str(x) for x in line_refs)
    assert manifest["batch_stop_max_lines"] == 10
    assert manifest["stop_subset_line_refs"] == line_refs[:10]
    assert manifest["git_revision"]

    daily = manifest["daily"]
    assert len(daily) == 8
    assert [row["date"] for row in daily] == [
        "2026-12-13",
        "2026-12-14",
        "2026-12-15",
        "2026-12-16",
        "2026-12-17",
        "2026-12-18",
        "2026-12-19",
        "2026-12-20",
    ]

    for row in daily:
        assert row["planned_rides"] == row["executed_rides"] + row["unmatched_planned_trips"]

    planned_sum = sum(row["planned_rides"] for row in daily)
    executed_sum = sum(row["executed_rides"] for row in daily)
    unmatched_sum = sum(row["unmatched_planned_trips"] for row in daily)

    assert planned_sum == 28337
    assert planned_sum == manifest["totals"]["planned_rides"]
    assert executed_sum == manifest["totals"]["executed_rides"]
    assert unmatched_sum == manifest["totals"]["unmatched_planned_trips"]
    assert planned_sum == executed_sum + unmatched_sum

    results = (_MANIFEST_PATH.parent / "results.md").read_text(encoding="utf-8")
    readme = (_REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert f"{planned_sum:,}" in readme
    assert "BATCH_LINE_REFS=" + manifest["batch_line_refs_env"] in results
    for row in daily:
        expected = (
            f"| {row['date']} | {row['day']} | {row['lines']} | {row['planned_rides']:,} "
            f"| {row['executed_rides']:,} | {row['unmatched_planned_trips']} |"
        )
        assert expected in results
