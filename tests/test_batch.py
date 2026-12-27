import json
from collections import Counter
from contextlib import nullcontext
from datetime import date, datetime
from types import SimpleNamespace

import pytest

from batch import cli, openbus, quality, raw_zone
from batch.openbus import ISRAEL_TZ, chunked, paged, service_day_window
from spark_jobs import batch_etl

DAY = date(2026, 12, 15)


class FakeResponse:
    def __init__(self, rows):
        self.rows = rows

    def raise_for_status(self):
        pass

    def json(self):
        return self.rows


class FakeSession:
    """Serves `rows` page by page and records every request's params."""

    def __init__(self, rows):
        self.rows = rows
        self.calls = []

    def get(self, url, params, timeout):
        self.calls.append((url, params))
        start = params["offset"]
        return FakeResponse(self.rows[start : start + params["limit"]])


# ---------------------------------------------------------------- openbus


def test_service_day_window_is_israel_local_with_night_tail():
    start, end = service_day_window(DAY)
    assert start == datetime(2026, 12, 15, 0, 0, tzinfo=ISRAEL_TZ)
    assert end == datetime(2026, 12, 16, 4, 0, tzinfo=ISRAEL_TZ)
    assert start.isoformat() == "2026-12-15T00:00:00+02:00"


def test_chunked():
    assert list(chunked([1, 2, 3, 4, 5], 2)) == [[1, 2], [3, 4], [5]]
    assert list(chunked([], 3)) == []


def test_paged_follows_offsets_until_a_short_page():
    session = FakeSession([{"id": i} for i in range(5)])
    rows = list(paged(session, "/x/list", {"a": 1}, page_size=2))
    assert [r["id"] for r in rows] == [0, 1, 2, 3, 4]
    assert [p["offset"] for _, p in session.calls] == [0, 2, 4]


def test_paged_stops_on_exact_multiple_with_one_empty_page():
    session = FakeSession([{"id": i} for i in range(4)])
    assert len(list(paged(session, "/x/list", {}, page_size=2))) == 4
    assert len(session.calls) == 3


def test_paged_rejects_error_payload():
    class ErrorSession(FakeSession):
        def get(self, url, params, timeout):
            return FakeResponse({"message": "statement timeout"})

    with pytest.raises(RuntimeError, match="statement timeout"):
        list(paged(ErrorSession([]), "/x/list", {}))


def test_actual_rides_query_uses_scheduled_time_window_and_line_batches(monkeypatch):
    monkeypatch.setattr(openbus, "LINES_PER_REQUEST", 2)
    session = FakeSession([])
    openbus.fetch_actual_rides(session, DAY, [5, 1, 3])
    params = [p for _, p in session.calls]
    assert [p["siri_route__line_refs"] for p in params] == ["1,3", "5"]
    assert params[0]["scheduled_start_time_from"] == "2026-12-15T00:00:00+02:00"
    assert params[0]["scheduled_start_time_to"] == "2026-12-16T04:00:00+02:00"


def test_planned_rides_query_filters_by_gtfs_date():
    session = FakeSession([])
    openbus.fetch_planned_rides(session, DAY, [7])
    url, params = session.calls[0]
    assert url.endswith("/gtfs_rides/list")
    assert params["gtfs_route__date_from"] == params["gtfs_route__date_to"] == "2026-12-15"
    assert params["gtfs_route__line_refs"] == "7"


def test_planned_ride_stops_query_batches_ids_with_arrival_window(monkeypatch):
    monkeypatch.setattr(openbus, "RIDES_PER_STOP_REQUEST", 2)
    session = FakeSession([])
    openbus.fetch_planned_ride_stops(session, DAY, [30, 10, 20])
    assert all(url.endswith("/gtfs_ride_stops/list") for url, _ in session.calls)
    params = [p for _, p in session.calls]
    assert [p["gtfs_ride_ids"] for p in params] == ["10,20", "30"]
    assert params[0]["arrival_time_from"] == "2026-12-15T00:00:00+02:00"
    assert params[0]["arrival_time_to"] == "2026-12-16T04:00:00+02:00"


def test_actual_ride_stops_query_batches_siri_ids(monkeypatch):
    monkeypatch.setattr(openbus, "RIDES_PER_STOP_REQUEST", 2)
    session = FakeSession([])
    openbus.fetch_actual_ride_stops(session, DAY, [9, 3, 6])
    assert all(url.endswith("/siri_ride_stops/list") for url, _ in session.calls)
    assert [p["siri_ride_ids"] for _, p in session.calls] == ["3,6", "9"]


def test_routes_use_larger_line_batches_and_service_date(monkeypatch):
    monkeypatch.setattr(openbus, "LINES_PER_REQUEST", 1)
    session = FakeSession([])
    openbus.fetch_routes(session, DAY, [5, 1, 3])
    assert all(url.endswith("/gtfs_routes/list") for url, _ in session.calls)
    params = [p for _, p in session.calls]
    assert [p["line_refs"] for p in params] == ["1,3", "5"]
    assert params[0]["date_from"] == params[0]["date_to"] == DAY.isoformat()


def test_stop_rides_match_selected_lines_by_primary_or_fallback_id():
    planned = [
        {"id": 10, "gtfs_route__line_ref": 1},
        {"id": 20, "gtfs_route__line_ref": 2},
        {"gtfs_route__line_ref": 1},
    ]
    actual = [
        {"id": 3, "gtfs_ride_id": 10},
        {"id": 1, "gtfs_ride_id": 20, "route_gtfs_ride_id": 10},
        {"id": 2, "gtfs_ride_id": 20},
        {"gtfs_ride_id": 10},
    ]
    assert cli._collect_stop_ride_ids(planned, actual, {1}) == ([10], [1, 3])


# ---------------------------------------------------------------- raw zone


def test_to_raw_docs_adds_id_and_lineage_and_drops_rows_without_id():
    docs = raw_zone.to_raw_docs([{"id": 1, "x": "a"}, {"x": "no id"}], "id", DAY, "src")
    assert len(docs) == 1
    assert docs[0]["_id"] == 1
    assert docs[0]["service_date"] == "2026-12-15"
    assert docs[0]["_source"] == "src"
    assert docs[0]["x"] == "a"


def test_landing_files_scan_day_before_and_after(tmp_path):
    for dt in ("2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17"):
        folder = tmp_path / "topic=transit.buses" / f"dt={dt}" / "hour=10"
        folder.mkdir(parents=True)
        (folder / "part-p0-o1-o2.ndjson").write_text("{}\n")
    files = raw_zone.landing_files(tmp_path, "transit.buses", DAY)
    assert [f.parent.parent.name for f in files] == [
        "dt=2026-12-14",
        "dt=2026-12-15",
        "dt=2026-12-16",
    ]


@pytest.mark.parametrize(
    ("timestamp", "kept"),
    [
        ("2026-12-15T10:00:00+00:00", True),
        ("2026-12-15T10:00:00Z", True),
        ("2026-12-14T22:30:00+00:00", True),  # 00:30 on Dec 15 in Israel
        ("2026-12-15T22:30:00+00:00", False),  # already Dec 16 in Israel
        ("not a date", False),
    ],
)
def test_ping_doc_assigns_israel_local_service_day(timestamp, kept):
    event = {"event_id": "e1", "timestamp": timestamp, "location": {"lat": 32.0, "lon": 34.8}}
    doc = raw_zone.ping_doc(event, DAY)
    assert (doc is not None) is kept
    if kept:
        assert doc["_id"] == "e1"
        assert (doc["lat"], doc["lon"]) == (32.0, 34.8)
        assert "location" not in doc


def test_read_pings_counts_bad_lines_and_keeps_going(tmp_path):
    path = tmp_path / "part.ndjson"
    good = {"event_id": "a", "timestamp": "2026-12-15T10:00:00+00:00", "location": {}}
    other_day = {**good, "event_id": "b", "timestamp": "2026-12-20T10:00:00+00:00"}
    path.write_text("\n".join([json.dumps(good), "{broken", json.dumps(other_day), "[1]"]) + "\n")
    stats = Counter()

    docs = list(raw_zone.read_pings([path], DAY, stats))

    assert [d["_id"] for d in docs] == ["a"]
    assert stats == {"kept": 1, "bad_json": 1, "other_day_or_invalid": 2}


# ---------------------------------------------------------------- quality


def test_quality_date_key():
    assert quality.date_key(DAY) == 20261215


def test_quality_checks_fail_on_violations():
    expected = [0] * len(quality.CHECKS)
    expected[2] = 3

    class Cursor:
        def __init__(self, results):
            self.results = iter(results)

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def execute(self, sql, params):
            assert params == {"dk": 20261215}

        def fetchone(self):
            return (next(self.results),)

    class Conn:
        def cursor(self):
            return Cursor(expected)

    results = quality.run_checks(Conn(), DAY)
    assert [v for _, v in results] == expected
    assert len(results) == len(quality.CHECKS)


# ---------------------------------------------------------------- extract scope


def test_siri_rides_of_plan_keeps_only_rides_of_this_service_day():
    from batch.cli import siri_rides_of_plan

    rows = [
        {"id": 1, "gtfs_ride_id": 10, "route_gtfs_ride_id": None},  # today's plan
        {"id": 2, "gtfs_ride_id": 999, "route_gtfs_ride_id": 11},  # fallback id is today's
        {"id": 3, "gtfs_ride_id": 20, "route_gtfs_ride_id": 20},  # night tail of the next day
        {"id": 4, "gtfs_ride_id": None, "route_gtfs_ride_id": None},  # unmatched
    ]
    assert [r["id"] for r in siri_rides_of_plan(rows, {10, 11})] == [1, 2]


def test_fixed_line_set_overrides_busiest_lines(monkeypatch):
    from batch import cli

    monkeypatch.setattr(cli.config, "BATCH_LINE_REFS", [7, 3])
    monkeypatch.setattr(cli.raw_zone, "top_lines", lambda *a: pytest.fail("must not query"))
    assert cli.analysed_lines(DAY, {"vehicle_pings": None}) == [7, 3]


def test_top_lines_in_window_aggregates_all_days():
    class FakeCollection:
        def aggregate(self, pipeline):
            self.pipeline = pipeline
            return [{"_id": 5}, {"_id": 2}]

    coll = FakeCollection()
    assert raw_zone.top_lines_in_window(coll, DAY, 3, 2) == [5, 2]
    match = coll.pipeline[0]["$match"]["service_date"]["$in"]
    assert match == ["2026-12-15", "2026-12-14", "2026-12-13"]


class InMemoryMongoCollection:
    """Minimal Mongo collection fake supporting staged chunked replace_day()."""

    def __init__(self, database, name: str):
        self.database = database
        self.name = name
        self.docs: dict[object, dict] = {}
        self.bulk_write_calls = 0
        self.fail_on_bulk_call: int | None = None

    def delete_many(self, query: dict):
        to_delete = [
            doc_id
            for doc_id, doc in self.docs.items()
            if all(doc.get(k) == v for k, v in query.items())
        ]
        for doc_id in to_delete:
            del self.docs[doc_id]
        return SimpleNamespace(deleted_count=len(to_delete))

    def bulk_write(self, operations, ordered: bool = False):
        self.bulk_write_calls += 1
        if self.fail_on_bulk_call == self.bulk_write_calls:
            raise RuntimeError(f"simulated bulk write failure on chunk {self.bulk_write_calls}")
        for op in operations:
            doc = dict(op._doc)
            self.docs[doc["_id"]] = doc

    def aggregate(self, pipeline):
        keep, union, output = pipeline
        assert output == {"$out": self.name}
        day = keep["$match"]["service_date"]["$ne"]
        stage = union["$unionWith"]
        docs = self.database[stage["coll"]].find(stage["pipeline"][0]["$match"])
        merged = {k: v for k, v in self.docs.items() if v["service_date"] != day}
        for doc in docs:
            if doc["_id"] in merged:
                raise RuntimeError("duplicate id during publication")
            merged[doc["_id"]] = doc
        self.docs = merged

    def distinct(self, key, query):
        return list({doc[key] for doc in self.find(query)})

    def count_documents(self, query: dict) -> int:
        return len(self.find(query))

    def find(self, query: dict) -> list[dict]:
        return [
            dict(doc)
            for doc in self.docs.values()
            if all(doc.get(k) == v for k, v in query.items())
        ]


class InMemoryMongoDB:
    def __init__(self):
        self.collections: dict[str, InMemoryMongoCollection] = {}

    def __getitem__(self, name: str) -> InMemoryMongoCollection:
        if name not in self.collections:
            self.collections[name] = InMemoryMongoCollection(self, name)
        return self.collections[name]


def test_replace_day_failed_second_chunk_preserves_live_day():
    db = InMemoryMongoDB()
    live = db["gtfs_rides"]
    staging = db["gtfs_rides__staging"]

    previous_day_docs = [
        {"_id": 1, "service_date": "2026-12-15", "version": "previous"},
        {"_id": 2, "service_date": "2026-12-15", "version": "previous"},
        {"_id": 3, "service_date": "2026-12-15", "version": "previous"},
    ]
    other_day_doc = {"_id": 99, "service_date": "2026-12-14", "version": "keep"}
    raw_zone.upsert_many(live, [*previous_day_docs, other_day_doc])

    incoming_docs = [
        {"_id": 10, "service_date": "2026-12-15", "version": "new"},
        {"_id": 11, "service_date": "2026-12-15", "version": "new"},
        {"_id": 12, "service_date": "2026-12-15", "version": "new"},
        {"_id": 13, "service_date": "2026-12-15", "version": "new"},
    ]

    # Fail on chunk 2 during staging write (chunk_size=2 -> 2 chunks).
    staging.fail_on_bulk_call = 2
    with pytest.raises(RuntimeError, match="chunk 2"):
        raw_zone.replace_day(live, DAY, incoming_docs, chunk_size=2)

    # Readers of the live collection still see the complete previous day untouched.
    assert sorted(live.find({"service_date": "2026-12-15"}), key=lambda d: d["_id"]) == (
        previous_day_docs
    )
    assert live.find({"service_date": "2026-12-14"}) == [other_day_doc]

    # Retry succeeds: stale staging is cleared, live day is replaced, staging is cleaned up.
    staging.fail_on_bulk_call = None
    assert raw_zone.replace_day(live, DAY, incoming_docs, chunk_size=2) == 4
    assert sorted(live.find({"service_date": "2026-12-15"}), key=lambda d: d["_id"]) == (
        incoming_docs
    )
    assert live.find({"service_date": "2026-12-14"}) == [other_day_doc]
    assert staging.count_documents({"service_date": "2026-12-15"}) == 0


def test_failed_publication_preserves_both_days():
    live = InMemoryMongoDB()["gtfs_rides"]
    original = [
        {"_id": 1, "service_date": DAY.isoformat()},
        {"_id": 2, "service_date": "2026-12-14"},
    ]
    raw_zone.upsert_many(live, original)
    incoming = [{"_id": i, "service_date": DAY.isoformat()} for i in (3, 2)]
    with pytest.raises(RuntimeError, match="duplicate id during publication"):
        raw_zone.replace_day(live, DAY, incoming, chunk_size=1)
    assert live.find({}) == original


def test_replace_day_aborts_when_staged_count_mismatches():
    db = InMemoryMongoDB()
    live = db["gtfs_rides"]
    previous = [{"_id": 1, "service_date": "2026-12-15", "version": "previous"}]
    raw_zone.upsert_many(live, previous)

    # Doc with mismatched service_date causes staged count for DAY to be 1 != 2.
    bad_docs = [
        {"_id": 10, "service_date": "2026-12-15"},
        {"_id": 11, "service_date": "2026-12-16"},
    ]
    with pytest.raises(RuntimeError, match="staged 1 docs"):
        raw_zone.replace_day(live, DAY, bad_docs, chunk_size=2)

    assert live.find({"service_date": "2026-12-15"}) == previous


# ---------------------------------------------------------------- Finding #5b: stop rerun policy


class FakeDwhCursor:
    """Records SQL executed in a transaction and returns configured quality-check counts."""

    def __init__(self, check_counts: list[int]):
        self.executed: list[tuple[str, dict]] = []
        self._check_iter = iter(check_counts)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql: str, params: dict):
        self.executed.append((sql, params))

    def fetchone(self):
        return (next(self._check_iter),)


class FakeDwhConn:
    """Fake psycopg2 connection tracking commit, rollback, close, and executed SQL."""

    def __init__(self, check_counts: list[int] | None = None):
        counts = (
            check_counts if check_counts is not None else [0] * len(batch_etl.MERGE_QUALITY_CHECKS)
        )
        self.cursor_obj = FakeDwhCursor(counts)
        self.committed = 0
        self.rolled_back = 0
        self.closed = False

    def cursor(self):
        return self.cursor_obj

    def commit(self):
        self.committed += 1

    def rollback(self):
        self.rolled_back += 1

    def close(self):
        self.closed = True


class FakeDataFrame:
    def __init__(self, rows: list[dict]):
        self.rows = rows

    def cache(self):
        return self

    def isEmpty(self) -> bool:
        return len(self.rows) == 0

    def count(self) -> int:
        return len(self.rows)

    def where(self, _cond: str):
        return self

    def withColumn(self, _name: str, _col):
        return self


def test_stop_rerun_policy_across_mongo_spark_and_dwh(monkeypatch):
    """Verify the same service date across all 3 stop modes in Mongo, Parquet, and Postgres."""
    db = InMemoryMongoDB()
    lake_partitions: dict[tuple[str, str], list[dict]] = {}
    dwh_state: dict[str, list[dict]] = {"stops": []}

    planned_rides = [{"id": 100, "gtfs_route__line_ref": 7}]
    actual_rides = [{"id": 200, "gtfs_ride_id": 100}]
    routes = [{"id": 300, "line_ref": 7}]
    stop_payload = {
        "planned": [{"id": 1001, "gtfs_ride_id": 100}],
        "actual": [{"id": 2001, "siri_ride_id": 200}],
    }

    monkeypatch.setattr(cli, "raw_db", lambda: db)
    monkeypatch.setattr(cli.config, "BATCH_LINE_REFS", [7])
    monkeypatch.setattr(cli, "http_session", lambda: nullcontext(object()))
    monkeypatch.setattr(cli.openbus, "fetch_planned_rides", lambda _s, _d, _l: planned_rides)
    monkeypatch.setattr(cli.openbus, "fetch_actual_rides", lambda _s, _d, _l: actual_rides)
    monkeypatch.setattr(cli.openbus, "fetch_routes", lambda _s, _d, _l: routes)
    monkeypatch.setattr(
        cli.openbus, "fetch_planned_ride_stops", lambda _s, _d, _ids: list(stop_payload["planned"])
    )
    monkeypatch.setattr(
        cli.openbus, "fetch_actual_ride_stops", lambda _s, _d, _ids: list(stop_payload["actual"])
    )

    # Wire Spark stop helpers to the same in-memory Mongo DB + Parquet partitions + DWH state.
    monkeypatch.setattr(
        batch_etl,
        "read_raw",
        lambda _spark, coll, day, _schema: FakeDataFrame(
            db[coll].find({"service_date": day.isoformat()})
        ),
    )
    monkeypatch.setattr(
        batch_etl,
        "_transforms",
        lambda: SimpleNamespace(
            silver_ride_stops=lambda planned, _actual, _rides: FakeDataFrame(list(planned.rows)),
            agg_stop_daily=lambda stops: FakeDataFrame(list(stops.rows)),
            dim_stop=lambda stops: FakeDataFrame(list(stops.rows)),
            fact_ride_stop=lambda stops: FakeDataFrame(list(stops.rows)),
        ),
    )
    monkeypatch.setattr(
        batch_etl,
        "_spark_functions",
        lambda: SimpleNamespace(lit=lambda v: SimpleNamespace(cast=lambda _t: v)),
    )
    monkeypatch.setattr(
        batch_etl,
        "write_lake",
        lambda df, path, _parts: lake_partitions.__setitem__(
            (path, DAY.isoformat()), list(df.rows)
        ),
    )
    monkeypatch.setattr(
        batch_etl,
        "delete_lake_partition",
        lambda _spark, path, day: lake_partitions.pop((path, day.isoformat()), None) is not None,
    )
    staged_tables: dict[str, list[dict]] = {}
    monkeypatch.setattr(
        batch_etl,
        "write_staging",
        lambda df, table: staged_tables.__setitem__(table, list(df.rows)),
    )

    def run_merge(stop_action: str) -> FakeDwhConn:
        conn = FakeDwhConn()
        monkeypatch.setattr(batch_etl.psycopg2, "connect", lambda **_kw: conn)
        batch_etl.merge_into_dwh(DAY, stop_action=stop_action)
        sqls = [sql for sql, _ in conn.cursor_obj.executed]
        if batch_etl.DELETE_STOPS_SQL in sqls:
            dwh_state["stops"] = []
        if batch_etl.MERGE_STOPS_SQL in sqls:
            dwh_state["stops"] = list(staged_tables["fact_ride_stop"])
        return conn

    # (a) Stops enabled with rows -> populates Mongo, Parquet, and DWH.
    monkeypatch.setattr(cli.config, "BATCH_STOP_MAX_LINES", 1)
    monkeypatch.setenv("BATCH_STOP_MAX_LINES", "1")
    cli.extract(DAY)
    assert len(db["gtfs_ride_stops"].find({"service_date": DAY.isoformat()})) == 1
    assert len(db["siri_ride_stops"].find({"service_date": DAY.isoformat()})) == 1

    action_a = batch_etl._run_stops_pipeline(
        spark=None, day=DAY, rides=FakeDataFrame(planned_rides)
    )
    assert action_a == batch_etl.STOP_ACTION_REPLACE
    assert ("silver/ride_stops", DAY.isoformat()) in lake_partitions
    assert ("gold/agg_stop_daily", DAY.isoformat()) in lake_partitions

    conn_a = run_merge(action_a)
    sqls_a = [sql for sql, _ in conn_a.cursor_obj.executed]
    assert batch_etl.DELETE_STOPS_SQL in sqls_a
    assert batch_etl.MERGE_SQL in sqls_a
    assert batch_etl.MERGE_STOPS_SQL in sqls_a
    assert len(dwh_state["stops"]) == 1

    # (b) Stops disabled (BATCH_STOP_MAX_LINES=0) -> PRESERVES Mongo, Parquet, and DWH stops.
    monkeypatch.setattr(cli.config, "BATCH_STOP_MAX_LINES", 0)
    monkeypatch.setenv("BATCH_STOP_MAX_LINES", "0")
    stop_payload["planned"] = []
    stop_payload["actual"] = []
    cli.extract(DAY)
    assert len(db["gtfs_ride_stops"].find({"service_date": DAY.isoformat()})) == 1
    assert len(db["siri_ride_stops"].find({"service_date": DAY.isoformat()})) == 1

    action_b = batch_etl._run_stops_pipeline(
        spark=None, day=DAY, rides=FakeDataFrame(planned_rides)
    )
    assert action_b == batch_etl.STOP_ACTION_PRESERVE
    assert ("silver/ride_stops", DAY.isoformat()) in lake_partitions
    assert ("gold/agg_stop_daily", DAY.isoformat()) in lake_partitions

    conn_b = run_merge(action_b)
    sqls_b = [sql for sql, _ in conn_b.cursor_obj.executed]
    assert batch_etl.DELETE_STOPS_SQL not in sqls_b
    assert batch_etl.MERGE_SQL in sqls_b
    assert batch_etl.MERGE_STOPS_SQL not in sqls_b
    assert len(dwh_state["stops"]) == 1

    # A smaller ride plan cannot orphan existing stop facts when stops are disabled.
    planned_rides[0]["id"] = 101
    with pytest.raises(RuntimeError, match="preserved stops"):
        cli.extract(DAY)
    assert list(db["gtfs_rides"].docs) == [100]
    planned_rides[0]["id"] = 100

    # (c) Stops enabled with 0 returned rows -> CLEARS Mongo, Parquet, and DWH consistently.
    monkeypatch.setattr(cli.config, "BATCH_STOP_MAX_LINES", 1)
    monkeypatch.setenv("BATCH_STOP_MAX_LINES", "1")
    cli.extract(DAY)
    assert db["gtfs_ride_stops"].find({"service_date": DAY.isoformat()}) == []
    assert db["siri_ride_stops"].find({"service_date": DAY.isoformat()}) == []

    action_c = batch_etl._run_stops_pipeline(
        spark=None, day=DAY, rides=FakeDataFrame(planned_rides)
    )
    assert action_c == batch_etl.STOP_ACTION_CLEAR
    assert ("silver/ride_stops", DAY.isoformat()) not in lake_partitions
    assert ("gold/agg_stop_daily", DAY.isoformat()) not in lake_partitions

    conn_c = run_merge(action_c)
    sqls_c = [sql for sql, _ in conn_c.cursor_obj.executed]
    assert batch_etl.DELETE_STOPS_SQL in sqls_c
    assert batch_etl.MERGE_SQL in sqls_c
    assert batch_etl.MERGE_STOPS_SQL not in sqls_c
    assert dwh_state["stops"] == []


def test_delete_lake_partition_removes_only_existing_partition():
    existing = {f"{batch_etl.LAKE}/silver/ride_stops/service_date=2026-12-15"}
    deleted: list[tuple[str, bool]] = []

    class FakeFS:
        def exists(self, path):
            return path.uri in existing

        def delete(self, path, recursive: bool):
            deleted.append((path.uri, recursive))
            existing.discard(path.uri)
            return True

    class FakePath:
        def __init__(self, uri: str):
            self.uri = uri

        def getFileSystem(self, _conf):
            return FakeFS()

    spark = SimpleNamespace(
        _jsc=SimpleNamespace(hadoopConfiguration=lambda: object()),
        _jvm=SimpleNamespace(
            org=SimpleNamespace(
                apache=SimpleNamespace(hadoop=SimpleNamespace(fs=SimpleNamespace(Path=FakePath)))
            )
        ),
    )

    assert batch_etl.delete_lake_partition(spark, "silver/ride_stops", DAY) is True
    assert deleted == [(f"{batch_etl.LAKE}/silver/ride_stops/service_date=2026-12-15", True)]
    assert batch_etl.delete_lake_partition(spark, "silver/ride_stops", DAY) is False
    existing.add(deleted[0][0])
    FakeFS.delete = lambda *_args: False
    with pytest.raises(OSError, match="clear partition"):
        batch_etl.delete_lake_partition(spark, "silver/ride_stops", DAY)


# ---------------------------------------------------------------- Finding #5d: transactional merge checks


def test_merge_quality_checks_stay_in_sync_with_batch_quality():
    assert batch_etl.MERGE_QUALITY_CHECKS == quality.CHECKS


def test_merge_into_dwh_rolls_back_when_quality_check_fails(monkeypatch):
    failing_counts = [0] * len(batch_etl.MERGE_QUALITY_CHECKS)
    failing_counts[2] = 4
    conn = FakeDwhConn(check_counts=failing_counts)
    monkeypatch.setattr(batch_etl.psycopg2, "connect", lambda **_kw: conn)

    with pytest.raises(RuntimeError, match="quality check\\(s\\) failed before commit"):
        batch_etl.merge_into_dwh(DAY, stop_action=batch_etl.STOP_ACTION_REPLACE)

    assert conn.rolled_back == 1
    assert conn.committed == 0
    assert conn.closed is True


def test_merge_into_dwh_commits_when_all_quality_checks_pass(monkeypatch):
    conn = FakeDwhConn()
    monkeypatch.setattr(batch_etl.psycopg2, "connect", lambda **_kw: conn)

    batch_etl.merge_into_dwh(DAY, stop_action=batch_etl.STOP_ACTION_REPLACE)

    assert conn.committed == 1
    assert conn.rolled_back == 0
    assert conn.closed is True
