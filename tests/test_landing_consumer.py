import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

import landing_consumer
from landing_consumer import landing_path, write_batch

WRITTEN_AT = datetime(2026, 12, 16, 9, 59, tzinfo=timezone.utc)


def test_landing_path_uses_utc_processing_time_and_offset_range():
    local = WRITTEN_AT.astimezone(timezone(timedelta(hours=2)))  # 11:59 in Israel
    path = landing_path(Path("base"), "transit.buses", local, 0, 5, 1234)
    assert path == Path(
        "base/topic=transit.buses/dt=2026-12-16/hour=09/part-p0-o000000000005-o000000001234.ndjson"
    )


def test_write_batch_one_file_per_partition_sorted_by_offset(tmp_path):
    batch = {
        "transit.buses": [(1, 11, b'{"b":1}'), (0, 3, b'{"a":2}'), (0, 2, b'{"a":1}')],
        "transit.alerts": [(0, 7, b"{broken")],
    }

    files = write_batch(tmp_path, WRITTEN_AT, batch)

    by_name = {f.name: f for f in files}
    assert set(by_name) == {
        "part-p0-o000000000002-o000000000003.ndjson",
        "part-p1-o000000000011-o000000000011.ndjson",
        "part-p0-o000000000007-o000000000007.ndjson",
    }
    p0 = by_name["part-p0-o000000000002-o000000000003.ndjson"]
    assert p0.read_bytes() == b'{"a":1}\n{"a":2}\n'
    # raw bytes are kept as-is, even when they are not valid JSON
    assert by_name["part-p0-o000000000007-o000000000007.ndjson"].read_bytes() == b"{broken\n"
    assert not list(tmp_path.rglob("*.tmp"))


def test_replaying_the_same_batch_overwrites_instead_of_duplicating(tmp_path):
    batch = {"transit.buses": [(0, 1, b"{}"), (0, 2, b"{}")]}
    write_batch(tmp_path, WRITTEN_AT, batch)
    write_batch(tmp_path, WRITTEN_AT, batch)

    files = list(tmp_path.rglob("*.ndjson"))
    assert len(files) == 1
    assert files[0].read_bytes() == b"{}\n{}\n"


def test_replay_across_hour_boundary_and_batch_sizes_dedups_by_event_id(tmp_path):
    records = [
        (0, 10, b'{"event_id":"e10","velocity_kmh":10.0}'),
        (0, 11, b'{"event_id":"e11","velocity_kmh":40.0}'),
        (0, 12, b'{"event_id":"e12","velocity_kmh":null}'),
    ]
    next_hour = WRITTEN_AT + timedelta(minutes=2)  # 10:01 UTC

    first_files = write_batch(tmp_path, WRITTEN_AT, {"transit.buses": records})
    replay_batch_a = write_batch(tmp_path, next_hour, {"transit.buses": records[:2]})
    replay_batch_b = write_batch(tmp_path, next_hour, {"transit.buses": records[2:]})

    all_files = sorted(tmp_path.rglob("*.ndjson"))
    assert len(all_files) == 3
    assert set(all_files) == set(first_files + replay_batch_a + replay_batch_b)
    assert first_files[0].read_bytes() == b"\n".join(r[2] for r in records) + b"\n"
    assert replay_batch_a[0].read_bytes() == b"\n".join(r[2] for r in records[:2]) + b"\n"
    assert replay_batch_b[0].read_bytes() == records[2][2] + b"\n"

    # At-least-once landing files contain overlapping offsets across hours/batch sizes,
    # so downstream consumers deduplicate by event_id to recover identical unique records.
    raw_lines = [
        line for path in all_files for line in path.read_text(encoding="utf-8").splitlines()
    ]
    assert len(raw_lines) == 6
    deduped = {json.loads(line)["event_id"]: json.loads(line) for line in raw_lines}
    assert deduped == {
        "e10": {"event_id": "e10", "velocity_kmh": 10.0},
        "e11": {"event_id": "e11", "velocity_kmh": 40.0},
        "e12": {"event_id": "e12", "velocity_kmh": None},
    }


def test_failed_write_leaves_neither_file_nor_tmp(tmp_path, monkeypatch):
    def boom(fd):
        raise OSError("disk full")

    monkeypatch.setattr(landing_consumer.os, "fsync", boom)
    with pytest.raises(OSError):
        write_batch(tmp_path, WRITTEN_AT, {"transit.buses": [(0, 1, b"{}")]})
    assert not [p for p in tmp_path.rglob("*") if p.is_file()]
