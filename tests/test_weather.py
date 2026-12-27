"""Offline mocked unit tests for Open-Meteo weather ingestion and as-of selection."""

from __future__ import annotations

import ast
import math
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
import requests

from batch import weather

SITE_KEY = "tlv-azrieli-v1"
SITE = weather.PILOT_SITES[SITE_KEY]
FETCHED_AT = datetime(2026, 12, 15, 5, 10, tzinfo=timezone.utc)

# Exact example timestamps from docs/route-comparison.md Section 6:
# 1797318000 = 2026-12-15T07:00:00Z -> covers 06:00-07:00 UTC (08:00-09:00 Israel).
T_0700 = 1797318000
T_0800 = 1797321600
T_0900 = 1797325200


def forecast_payload(
    *,
    times=None,
    precip=None,
    probs=None,
    units=None,
    utc_offset_seconds=0,
) -> dict:
    return {
        "latitude": 32.07,
        "longitude": 34.79,
        "utc_offset_seconds": utc_offset_seconds,
        "hourly_units": units
        if units is not None
        else {"time": "unixtime", "precipitation": "mm", "precipitation_probability": "%"},
        "hourly": {
            "time": [T_0700, T_0800, T_0900] if times is None else times,
            "precipitation": [0.7, 0.0, None] if precip is None else precip,
            "precipitation_probability": [80, 0, None] if probs is None else probs,
        },
    }


def archive_payload(*, times=None, precip=None, units=None) -> dict:
    return {
        "latitude": 32.07,
        "longitude": 34.79,
        "utc_offset_seconds": 0,
        "hourly_units": units if units is not None else {"time": "unixtime", "precipitation": "mm"},
        "hourly": {
            "time": [T_0700, T_0800, T_0900] if times is None else times,
            "precipitation": [0.7, 0.0, None] if precip is None else precip,
        },
    }


class FakeResponse:
    def __init__(self, payload, status_error: Exception | None = None):
        self._payload = payload
        self._status_error = status_error

    def raise_for_status(self):
        if self._status_error is not None:
            raise self._status_error

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, responses):
        self._responses = list(responses)
        self.calls = []

    def get(self, url, params, timeout):
        self.calls.append((url, dict(params), timeout))
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class FakeCollection:
    """Minimal in-memory Mongo collection implementing find_one and bulk_write."""

    name = "weather_snapshots"

    def __init__(self):
        self.docs = {}

    def find_one(self, filt):
        return self.docs.get(filt["_id"])

    def bulk_write(self, operations, ordered=False):
        for op in operations:
            doc = dict(op._doc)
            self.docs[doc["_id"]] = doc


class FakeCursor:
    def __init__(self, conn):
        self.conn = conn
        self.rowcount = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def execute(self, sql, params):
        if "INTO dwh.weather_site" in sql:
            site_key, lat, lon = params
            self.conn.sites[site_key] = (lat, lon)
            self.rowcount = 1
        elif "INTO dwh.stop_weather_site" in sql:
            site_key, stop_key = params
            if stop_key in self.conn.dim_stops:
                self.conn.stop_sites[stop_key] = site_key
                self.rowcount = 1
            else:
                self.rowcount = 0

    def executemany(self, sql, rows):
        if self.conn.fail_on_hours:
            raise RuntimeError("simulated Postgres failure")
        for row in rows:
            (
                site_key,
                hour_start_utc,
                source_kind,
                fetched_at,
                model_run_at,
                precip,
                prob,
                raw_id,
            ) = row
            key = (site_key, source_kind, hour_start_utc, fetched_at)
            self.conn.hours[key] = {
                "site_key": site_key,
                "hour_start_utc": hour_start_utc,
                "source_kind": source_kind,
                "fetched_at": fetched_at,
                "model_run_at": model_run_at,
                "precipitation_mm": precip,
                "probability_pct": prob,
                "raw_id": raw_id,
            }
        self.rowcount = len(rows)


class FakeConn:
    """In-memory transactional stand-in for psycopg2 connection."""

    def __init__(self, dim_stops=(21472,), fail_on_hours=False):
        self.dim_stops = set(dim_stops)
        self.fail_on_hours = fail_on_hours
        self.sites = {}
        self.stop_sites = {}
        self.hours = {}
        self.commits = 0
        self.rollbacks = 0

    def __enter__(self):
        self._snapshot = (dict(self.sites), dict(self.stop_sites), dict(self.hours))
        return self

    def __exit__(self, exc_type, exc, tb):
        if exc_type is not None:
            self.sites, self.stop_sites, self.hours = self._snapshot
            self.rollbacks += 1
            return False
        self.commits += 1
        return False

    def cursor(self):
        return FakeCursor(self)


# ---------------------------------------------------------------- request builders & HTTP


def test_fetch_archive_pads_date_bounds_and_requests_gmt_unixtime():
    session = FakeSession([FakeResponse(archive_payload())])
    payload = weather.fetch_archive(session, SITE, date(2026, 12, 13), date(2026, 12, 20))

    assert payload["hourly"]["time"][0] == T_0700
    url, params, timeout = session.calls[0]
    assert url == weather.ARCHIVE_URL
    assert timeout == weather.DEFAULT_TIMEOUT
    assert params == {
        "latitude": 32.074584,
        "longitude": 34.790607,
        "start_date": "2026-12-12",
        "end_date": "2026-12-22",
        "hourly": "precipitation",
        "timezone": "GMT",
        "timeformat": "unixtime",
    }


def test_fetch_archive_rejects_reversed_date_range():
    session = FakeSession([])
    with pytest.raises(ValueError, match="end_date"):
        weather.fetch_archive(session, SITE, date(2026, 12, 20), date(2026, 12, 13))


def test_fetch_forecast_requests_precipitation_and_probability():
    session = FakeSession([FakeResponse(forecast_payload())])
    weather.fetch_forecast(session, SITE, forecast_days=3)

    url, params, _ = session.calls[0]
    assert url == weather.FORECAST_URL
    assert params == {
        "latitude": 32.074584,
        "longitude": 34.790607,
        "hourly": "precipitation,precipitation_probability",
        "timezone": "GMT",
        "timeformat": "unixtime",
        "forecast_days": 3,
    }


def test_http_timeout_propagates_without_touching_storage():
    session = FakeSession([requests.Timeout("Open-Meteo timed out")])
    collection = FakeCollection()
    conn = FakeConn()

    with pytest.raises(requests.Timeout):
        weather.ingest_forecast(
            SITE_KEY,
            run_id="run-timeout",
            session=session,
            collection=collection,
            conn=conn,
            now_utc=FETCHED_AT,
        )

    assert collection.docs == {}
    assert conn.hours == {}


def test_open_meteo_error_json_is_rejected():
    session = FakeSession([FakeResponse({"error": True, "reason": "Rate limit exceeded"})])
    with pytest.raises(ValueError, match="Rate limit exceeded"):
        weather.fetch_forecast(session, SITE)


# ---------------------------------------------------------------- parsing & validation


def test_parse_hourly_payload_shifts_utc_minus_one_hour_and_preserves_none_vs_zero():
    rows = weather.parse_hourly_payload(
        forecast_payload(),
        site_key=SITE_KEY,
        source_kind="forecast",
        fetched_at=FETCHED_AT,
        raw_id="snap-1",
    )

    assert len(rows) == 3
    assert [r["hour_start_utc"] for r in rows] == [
        datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc),
        datetime(2026, 12, 15, 7, 0, tzinfo=timezone.utc),
        datetime(2026, 12, 15, 8, 0, tzinfo=timezone.utc),
    ]

    # Wet value
    assert rows[0]["precipitation_mm"] == 0.7
    assert rows[0]["probability_pct"] == 80

    # Zero must stay 0.0 / 0 (dry), never coerced to None
    assert rows[1]["precipitation_mm"] == 0.0
    assert rows[1]["precipitation_mm"] is not None
    assert rows[1]["probability_pct"] == 0
    assert rows[1]["probability_pct"] is not None

    # Missing must stay None (unknown), never coerced to 0.0
    assert rows[2]["precipitation_mm"] is None
    assert rows[2]["probability_pct"] is None


@pytest.mark.parametrize(
    "units",
    [
        {"time": "iso8601", "precipitation": "mm", "precipitation_probability": "%"},
        {"time": "unixtime", "precipitation": "inch", "precipitation_probability": "%"},
        {"time": "unixtime", "precipitation": "mm", "precipitation_probability": "ratio"},
        {"time": "unixtime", "precipitation": "mm"},
    ],
)
def test_parse_hourly_payload_rejects_invalid_units(units):
    with pytest.raises(ValueError, match="hourly_units"):
        weather.parse_hourly_payload(
            forecast_payload(units=units),
            site_key=SITE_KEY,
            source_kind="forecast",
            fetched_at=FETCHED_AT,
            raw_id="snap-bad-units",
        )


def test_parse_hourly_payload_rejects_nonzero_utc_offset():
    with pytest.raises(ValueError, match="utc_offset_seconds"):
        weather.parse_hourly_payload(
            forecast_payload(utc_offset_seconds=7200),
            site_key=SITE_KEY,
            source_kind="forecast",
            fetched_at=FETCHED_AT,
            raw_id="snap-tz",
        )


@pytest.mark.parametrize(
    "bad_kwargs",
    [
        {"times": [], "precip": [], "probs": []},
        {"times": [T_0700, T_0800], "precip": [0.1], "probs": [10, 20]},
        {"times": [T_0700, T_0800], "precip": [0.1, 0.2], "probs": [10]},
        {"times": [T_0700, T_0700 + 7200], "precip": [0.1, 0.2], "probs": [10, 20]},
        {"times": [T_0800, T_0700], "precip": [0.1, 0.2], "probs": [10, 20]},
        {"times": [T_0700 + 1800], "precip": [0.1], "probs": [10]},
    ],
)
def test_parse_hourly_payload_rejects_partial_empty_or_non_monotonic_arrays(bad_kwargs):
    with pytest.raises(ValueError):
        weather.parse_hourly_payload(
            forecast_payload(**bad_kwargs),
            site_key=SITE_KEY,
            source_kind="forecast",
            fetched_at=FETCHED_AT,
            raw_id="snap-bad-arrays",
        )


@pytest.mark.parametrize(
    ("precip", "probs"),
    [
        ([-0.1, 0.0, 0.0], [10, 20, 30]),
        ([math.nan, 0.0, 0.0], [10, 20, 30]),
        ([math.inf, 0.0, 0.0], [10, 20, 30]),
        ([True, 0.0, 0.0], [10, 20, 30]),
        ([0.0, 0.0, 0.0], [-1, 20, 30]),
        ([0.0, 0.0, 0.0], [101, 20, 30]),
        ([0.0, 0.0, 0.0], [12.5, 20, 30]),
        ([0.0, 0.0, 0.0], [False, 20, 30]),
    ],
)
def test_parse_hourly_payload_rejects_out_of_range_or_non_finite_values(precip, probs):
    with pytest.raises(ValueError):
        weather.parse_hourly_payload(
            forecast_payload(precip=precip, probs=probs),
            site_key=SITE_KEY,
            source_kind="forecast",
            fetched_at=FETCHED_AT,
            raw_id="snap-bad-values",
        )


# ---------------------------------------------------------------- idempotency, retries & revisions


def test_repeated_run_id_reuses_snapshot_and_original_fetched_at():
    first_time = datetime(2026, 12, 15, 5, 10, tzinfo=timezone.utc)
    retry_time = datetime(2026, 12, 15, 5, 14, tzinfo=timezone.utc)
    session = FakeSession([FakeResponse(forecast_payload())])
    collection = FakeCollection()
    conn = FakeConn()

    first = weather.ingest_forecast(
        SITE_KEY,
        run_id="scheduled__2026-12-15T05:10:00Z",
        session=session,
        collection=collection,
        conn=conn,
        now_utc=first_time,
    )
    second = weather.ingest_forecast(
        SITE_KEY,
        run_id="scheduled__2026-12-15T05:10:00Z",
        session=session,
        collection=collection,
        conn=conn,
        now_utc=retry_time,
    )

    assert len(session.calls) == 1  # retry reused Mongo snapshot without hitting Open-Meteo again
    assert first["reused"] is False
    assert second["reused"] is True
    assert second["fetched_at"] == first_time
    assert len(collection.docs) == 1
    assert len(conn.hours) == 3  # idempotent upsert: zero duplicate rows


def test_late_archive_values_filled_on_subsequent_reconciliation_run():
    early_run_at = datetime(2026, 12, 16, 4, 15, tzinfo=timezone.utc)
    late_run_at = datetime(2026, 12, 18, 4, 15, tzinfo=timezone.utc)
    session = FakeSession(
        [
            # First run: trailing archive hour not yet published (None)
            FakeResponse(archive_payload(precip=[0.7, 0.0, None])),
            # Later reconciliation run: trailing archive hour now published (1.4 mm)
            FakeResponse(archive_payload(precip=[0.7, 0.0, 1.4])),
        ]
    )
    collection = FakeCollection()
    conn = FakeConn()

    weather.ingest_archive(
        SITE_KEY,
        date(2026, 12, 13),
        date(2026, 12, 15),
        run_id="archive-day1",
        session=session,
        collection=collection,
        conn=conn,
        now_utc=early_run_at,
    )
    weather.ingest_archive(
        SITE_KEY,
        date(2026, 12, 13),
        date(2026, 12, 15),
        run_id="archive-day3",
        session=session,
        collection=collection,
        conn=conn,
        now_utc=late_run_at,
    )

    hour_0800 = datetime(2026, 12, 15, 8, 0, tzinfo=timezone.utc)
    assert conn.hours[(SITE_KEY, "archive", hour_0800, early_run_at)]["precipitation_mm"] is None
    assert conn.hours[(SITE_KEY, "archive", hour_0800, late_run_at)]["precipitation_mm"] == 1.4


def test_revised_forecasts_preserve_both_versions_for_replay():
    t_0510 = datetime(2026, 12, 15, 5, 10, tzinfo=timezone.utc)
    t_0540 = datetime(2026, 12, 15, 5, 40, tzinfo=timezone.utc)
    session = FakeSession(
        [
            FakeResponse(forecast_payload(precip=[0.2, 0.0, 0.0], probs=[40, 10, 10])),
            FakeResponse(forecast_payload(precip=[1.8, 0.5, 0.0], probs=[90, 60, 10])),
        ]
    )
    collection = FakeCollection()
    conn = FakeConn()

    weather.ingest_forecast(
        SITE_KEY,
        run_id="fc-0510",
        session=session,
        collection=collection,
        conn=conn,
        now_utc=t_0510,
    )
    weather.ingest_forecast(
        SITE_KEY,
        run_id="fc-0540",
        session=session,
        collection=collection,
        conn=conn,
        now_utc=t_0540,
    )

    hour_0600 = datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc)
    assert len(conn.hours) == 6
    assert conn.hours[(SITE_KEY, "forecast", hour_0600, t_0510)]["precipitation_mm"] == 0.2
    assert conn.hours[(SITE_KEY, "forecast", hour_0600, t_0540)]["precipitation_mm"] == 1.8


def test_missing_site_raises_value_error():
    with pytest.raises(ValueError, match="Unknown weather site"):
        weather.get_site("unknown-site-v9")

    with pytest.raises(ValueError, match="Unknown weather site"):
        weather.ingest_forecast(
            "unknown-site-v9",
            session=FakeSession([]),
            collection=FakeCollection(),
            conn=FakeConn(),
        )


def test_upsert_weather_hours_handles_missing_dim_stop_and_rolls_back_on_error():
    rows = weather.parse_hourly_payload(
        archive_payload(),
        site_key=SITE_KEY,
        source_kind="archive",
        fetched_at=FETCHED_AT,
        raw_id="snap-a",
    )

    # Stop absent in dwh.dim_stop -> site and hours still load cleanly, mapping skipped
    conn_no_stop = FakeConn(dim_stops=())
    assert weather.upsert_weather_hours(conn_no_stop, SITE, rows) == 3
    assert SITE_KEY in conn_no_stop.sites
    assert conn_no_stop.stop_sites == {}
    assert len(conn_no_stop.hours) == 3

    # Failure during hourly upsert rolls back the entire transaction
    conn_fail = FakeConn(dim_stops=(21472,), fail_on_hours=True)
    with pytest.raises(RuntimeError, match="simulated Postgres failure"):
        weather.upsert_weather_hours(conn_fail, SITE, rows)
    assert conn_fail.rollbacks == 1
    assert conn_fail.sites == {}
    assert conn_fail.stop_sites == {}
    assert conn_fail.hours == {}


def test_build_snapshot_doc_stores_coords_and_sanitized_params():
    params = weather.archive_params(SITE, date(2026, 12, 13), date(2026, 12, 20))
    params["secret_token"] = "must-not-be-stored"
    doc = weather.build_snapshot_doc(
        SITE_KEY, "archive", params, archive_payload(), FETCHED_AT, "run-1"
    )

    assert doc["_id"] == "open-meteo:tlv-azrieli-v1:archive:2026-12-12..2026-12-22:run-1"
    assert "secret_token" not in doc["params"]
    assert doc["requested_coords"] == {"latitude": 32.074584, "longitude": 34.790607}
    assert doc["returned_coords"] == {"latitude": 32.07, "longitude": 34.79}
    assert doc["fetched_at"] == FETCHED_AT.isoformat()


# ---------------------------------------------------------------- as-of forecast replay


def test_select_as_of_forecast_excludes_stale_and_future_snapshots():
    target = datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc)
    decision_at = datetime(2026, 12, 15, 5, 30, tzinfo=timezone.utc)
    rows = [
        {
            "source_kind": "forecast",
            "hour_start_utc": target,
            "fetched_at": datetime(2026, 12, 15, 3, 0, tzinfo=timezone.utc),
            "model_run_at": None,
            "precipitation_mm": 0.1,
            "probability_pct": 20,
        },
        {
            "source_kind": "forecast",
            "hour_start_utc": target,
            "fetched_at": datetime(2026, 12, 15, 5, 10, tzinfo=timezone.utc),
            "model_run_at": datetime(2026, 12, 15, 5, 0, tzinfo=timezone.utc),
            "precipitation_mm": 0.7,
            "probability_pct": 80,
        },
        {
            "source_kind": "forecast",
            "hour_start_utc": target,
            "fetched_at": datetime(2026, 12, 15, 5, 40, tzinfo=timezone.utc),
            "model_run_at": None,
            "precipitation_mm": 2.5,
            "probability_pct": 95,
        },
    ]

    chosen = weather.select_as_of_forecast(rows, decision_at, max_age_minutes=120)
    assert chosen is not None
    assert chosen["fetched_at"] == datetime(2026, 12, 15, 5, 10, tzinfo=timezone.utc)
    assert chosen["precipitation_mm"] == 0.7


def test_select_as_of_forecast_excludes_future_model_run_and_returns_none_if_empty():
    target = datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc)
    decision_at = datetime(2026, 12, 15, 5, 30, tzinfo=timezone.utc)
    rows = [
        {
            "source_kind": "forecast",
            "hour_start_utc": target,
            "fetched_at": datetime(2026, 12, 15, 5, 10, tzinfo=timezone.utc),
            "model_run_at": datetime(2026, 12, 15, 5, 35, tzinfo=timezone.utc),
            "precipitation_mm": 0.7,
            "probability_pct": 80,
        },
        {
            "source_kind": "archive",
            "hour_start_utc": target,
            "fetched_at": datetime(2026, 12, 15, 5, 20, tzinfo=timezone.utc),
            "model_run_at": None,
            "precipitation_mm": 0.7,
            "probability_pct": None,
        },
    ]

    assert weather.select_as_of_forecast(rows, decision_at, max_age_minutes=120) is None
    assert "make_interval(mins => q.max_age_minutes)" in weather.AS_OF_FORECAST_SQL
    assert "ORDER BY h.fetched_at DESC" in weather.AS_OF_FORECAST_SQL


# ---------------------------------------------------------------- CLI, SQL, and DAG static checks


def test_cli_parser_accepts_archive_and_forecast_commands():
    parser = weather.build_parser()

    archive_args = parser.parse_args(
        ["archive", "--from", "2026-12-13", "--to", "2026-12-20", "--site", SITE_KEY]
    )
    assert archive_args.command == "archive"
    assert archive_args.date_from == date(2026, 12, 13)
    assert archive_args.date_to == date(2026, 12, 20)
    assert archive_args.site == SITE_KEY

    forecast_args = parser.parse_args(["forecast", "--site", SITE_KEY, "--days", "5"])
    assert forecast_args.command == "forecast"
    assert forecast_args.site == SITE_KEY
    assert forecast_args.days == 5


def test_sql_migration_and_init_script_and_dag_syntax():
    root = Path(__file__).resolve().parent.parent

    weather_sql = (root / "docker/postgres/sql/weather.sql").read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS dwh.weather_site" in weather_sql
    assert "CREATE TABLE IF NOT EXISTS dwh.stop_weather_site" in weather_sql
    assert "CREATE TABLE IF NOT EXISTS dwh.weather_hour" in weather_sql
    assert (
        "GRANT SELECT ON dwh.weather_site, dwh.stop_weather_site, dwh.weather_hour TO analyst_ro;"
        in weather_sql
    )

    init_bytes = (root / "docker/postgres/init.sh").read_bytes()
    assert b"\r\n" not in init_bytes
    init_text = init_bytes.decode("utf-8")
    assert init_text.index("dwh_schema.sql") < init_text.index("weather.sql")

    dag_source = (root / "dags/transit_weather.py").read_text(encoding="utf-8")
    ast.parse(dag_source)
    assert "transit_weather_archive" in dag_source
    assert "15 4 * * *" in dag_source
    assert "transit_weather_forecast" in dag_source
    assert "10 * * * *" in dag_source
    assert "WEATHER_ENABLED" in dag_source


def test_snapshot_availability_uses_response_time(monkeypatch):
    received = False

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 15, 5, 11 if received else 9, tzinfo=tz)

    def fetch(*args, **kwargs):
        nonlocal received
        received = True
        return forecast_payload()

    monkeypatch.setattr(weather, "datetime", Clock)
    monkeypatch.setattr(weather, "fetch_forecast", fetch)
    result = weather.ingest_forecast(
        SITE_KEY,
        run_id="delayed",
        session=FakeSession([]),
        collection=FakeCollection(),
        conn=FakeConn(),
    )
    assert result["fetched_at"].minute == 11


def test_weather_dags_keep_runtime_parameters_out_of_shell_source():
    path = Path(__file__).resolve().parents[1] / "dags/transit_weather.py"
    dag = ast.parse(path.read_text(encoding="utf-8"))
    commands = [
        kw.value for kw in ast.walk(dag) if isinstance(kw, ast.keyword) and kw.arg == "bash_command"
    ]
    assert len(commands) == 2
    for command in commands:
        assert "{{" not in ast.unparse(command)
