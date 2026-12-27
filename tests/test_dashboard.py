"""Unit tests for the Streamlit dashboard read-only data layer."""

from datetime import date, datetime, timezone
from decimal import Decimal

import psycopg2
import pytest
import requests

from dashboard import data


class _FakeResponse:
    def __init__(self, status_code, payload=None):
        self.status_code = status_code
        self._payload = payload or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"HTTP {self.status_code}")

    def json(self):
        return self._payload


def _stub_query(monkeypatch, rows):
    captured = {}

    def fake_query(sql, params=None):
        captured["sql"] = sql
        captured["params"] = params
        return rows

    monkeypatch.setattr(data, "query_rows", fake_query)
    return captured


def test_get_pg_config_defaults_and_overrides(monkeypatch):
    monkeypatch.setattr(data, "load_dotenv", lambda: None)
    for var in (
        "DWH_HOST",
        "DWH_PORT",
        "DWH_DB",
        "DWH_ANALYST_USER",
        "DWH_ANALYST_PASSWORD",
    ):
        monkeypatch.delenv(var, raising=False)

    default_cfg = data.get_pg_config()
    assert default_cfg["host"] == "127.0.0.1"
    assert default_cfg["port"] == 5434
    assert default_cfg["dbname"] == "transit_dwh"
    assert default_cfg["user"] == "analyst_ro"

    monkeypatch.setenv("DWH_HOST", "postgres")
    monkeypatch.setenv("DWH_PORT", "5432")
    monkeypatch.setenv("DWH_ANALYST_PASSWORD", "custom_ro_pass")

    override_cfg = data.get_pg_config()
    assert override_cfg["host"] == "postgres"
    assert override_cfg["port"] == 5432
    assert override_cfg["password"] == "custom_ro_pass"


def test_status_to_rgb():
    assert data.status_to_rgb("FLOWING") == data.STATUS_COLORS_RGB["FLOWING"]
    assert data.status_to_rgb("congested") == data.STATUS_COLORS_RGB["CONGESTED"]
    assert data.status_to_rgb("STOPPED") == data.STATUS_COLORS_RGB["STOPPED"]
    assert data.status_to_rgb(None) == data.DEFAULT_COLOR_RGB
    assert data.status_to_rgb("UNKNOWN") == data.DEFAULT_COLOR_RGB


def test_missing_speed_is_distinct_from_a_stationary_bus():
    bus = {"location": {"lat": 32.08, "lon": 34.78}}
    missing, stopped = data.deduplicate_latest_buses(
        [bus, {**bus, "traffic_status": "STOPPED", "velocity_kmh": 0}]
    )
    assert missing["velocity_kmh"] is None
    assert missing["traffic_status"] == "UNKNOWN"
    assert missing["speed_label"] == "לא דווחה"
    assert stopped["speed_label"] == '0 קמ"ש'


def test_deduplicate_latest_buses():
    hits = [
        {
            "vehicle_id": "v1",
            "operator_name": "דן",
            "line_number": "63",
            "velocity_kmh": 35,
            "traffic_status": "FLOWING",
            "timestamp": "2026-12-20T12:05:00Z",
            "location": {"lat": 32.08, "lon": 34.78},
        },
        {
            # Older duplicate for v1 - should be skipped
            "vehicle_id": "v1",
            "operator_name": "דן",
            "line_number": "63",
            "velocity_kmh": 0,
            "traffic_status": "STOPPED",
            "timestamp": "2026-12-20T12:00:00Z",
            "location": {"lat": 32.07, "lon": 34.77},
        },
        {
            # Missing coordinates - should be dropped
            "vehicle_id": "v2",
            "operator_name": "קווים",
            "location": {},
        },
        {
            "vehicle_id": "v3",
            "operator_name": "סופרבוס",
            "line_number": "58",
            "velocity_kmh": 10,
            "traffic_status": "CONGESTED",
            "timestamp": "2026-12-20T12:04:00Z",
            "location": {"lat": 32.81, "lon": 34.99},
        },
    ]

    result = data.deduplicate_latest_buses(hits)
    assert [row["vehicle_id"] for row in result] == ["v1", "v3"]
    assert result[0]["velocity_kmh"] == 35
    assert result[0]["lat"] == 32.08
    assert result[0]["color"] == data.STATUS_COLORS_RGB["FLOWING"]
    assert result[1]["color"] == data.STATUS_COLORS_RGB["CONGESTED"]


def test_fetch_daily_kpis_empty_and_populated(monkeypatch):
    captured = _stub_query(
        monkeypatch,
        [{"planned_rides": 100, "executed_rides": 95, "missed_rides": 5, "missed_pct": 5.0}],
    )
    day = date(2026, 12, 15)
    res = data.fetch_daily_kpis(day, "דן")

    assert res["missed_rides"] == 5
    assert captured["params"] == (day, "דן", "דן")
    # Same ride-weighted formula as the daily trends, so both tabs show the same number.
    assert data.WEIGHTED_DURATION_DELTA_SQL in captured["sql"]
    assert "AVG(a.avg_duration_delta_min)" not in captured["sql"]

    _stub_query(monkeypatch, [])
    assert data.fetch_daily_kpis(day) == {}


def test_fetch_live_buses_filters_and_handles_errors(monkeypatch):
    sent_bodies = []

    def fake_post(url, json, timeout):
        assert url == "http://es:9200/transit-buses/_search"
        assert timeout == 5
        sent_bodies.append(json)
        return _FakeResponse(
            200,
            {
                "hits": {
                    "hits": [
                        {
                            "_source": {
                                "vehicle_id": "v9",
                                "operator_name": "קווים",
                                "line_number": "20",
                                "traffic_status": "STOPPED",
                                "location": {"lat": 32.1, "lon": 34.8},
                            }
                        }
                    ]
                }
            },
        )

    monkeypatch.setattr(data.requests, "post", fake_post)
    rows = data.fetch_live_buses(limit=100, operator_name="קווים", es_url="http://es:9200/")
    assert len(rows) == 1
    assert sent_bodies[0]["query"] == {"term": {"operator_name": "קווים"}}

    monkeypatch.setattr(data.requests, "post", lambda *_a, **_kw: _FakeResponse(404))
    assert data.fetch_live_buses(es_url="http://es:9200") == []

    def raise_conn_error(*_a, **_kw):
        raise requests.ConnectionError("ES unreachable")

    monkeypatch.setattr(data.requests, "post", raise_conn_error)
    assert data.fetch_live_buses(es_url="http://es:9200") == []


def test_line_location_url():
    assert data.line_location_url({"lat": 32.082250833, "lon": 34.835709}) == (
        "https://www.google.com/maps/search/?api=1&query=32.08225,34.83571"
    )
    for location in (None, {}, {"lat": 32}, {"lat": None, "lon": 35}, {"lat": 32, "lon": 181}):
        assert data.line_location_url(location) is None


def test_fetch_live_line_speeds_sorts_desc(monkeypatch):
    def fake_post(url, json, timeout):
        assert url == "http://es:9200/transit-line-speed/_search"
        assert json["size"] == 1
        # Sorting a capped result locally cannot recover a newer window outside that page.
        assert json["sort"] == [{"window_end": {"order": "desc"}}]
        latest = {"line_number": "2", "window_end": "2026-12-21T12:15:00Z"}
        return _FakeResponse(200, {"hits": {"hits": [{"_source": latest}]}})

    monkeypatch.setattr(data.requests, "post", fake_post)
    rows = data.fetch_live_line_speeds(limit=1, es_url="http://es:9200")
    assert [r["line_number"] for r in rows] == ["2"]


def test_delay_to_rgb():
    assert data.delay_to_rgb(None) == data.DEFAULT_COLOR_RGB
    assert data.delay_to_rgb(-1.5) == data.DELAY_COLORS_RGB["ON_TIME"]
    assert data.delay_to_rgb(5.0) == data.DELAY_COLORS_RGB["ON_TIME"]
    assert data.delay_to_rgb(10.2) == data.DELAY_COLORS_RGB["MODERATE"]
    assert data.delay_to_rgb(28.4) == data.DELAY_COLORS_RGB["SEVERE"]


def test_prepare_stop_map_rows():
    rows = [
        {
            "operator_name": "סופרבוס",
            "line_number": "143",
            "stop_code": 31424,
            "stop_name": "רכבת קריית אריה",
            "city": "פתח תקווה",
            "lat": Decimal("32.104500"),
            "lon": Decimal("34.863200"),
            "valid_delay_stops": 8,
            "avg_delay_min": Decimal("51.7"),
            "p90_delay_min": Decimal("75.4"),
            "on_time_pct": Decimal("0.00"),
        },
        {
            "operator_name": "דן",
            "line_number": "63",
            "stop_code": 99999,
            "stop_name": "Missing coords",
            "lat": None,
            "lon": Decimal("34.780000"),
            "avg_delay_min": Decimal("2.0"),
        },
    ]

    prepared = data.prepare_stop_map_rows(rows)
    assert len(prepared) == 1
    first = prepared[0]
    assert first["lat"] == 32.1045 and first["lon"] == 34.8632
    assert first["avg_delay_min"] == 51.7
    assert first["color"] == data.DELAY_COLORS_RGB["SEVERE"]
    assert first["radius"] == 500


def test_fetch_stop_delays(monkeypatch):
    day = date(2026, 12, 15)

    # Default (limit=None) fetches ALL rows with no LIMIT clause.
    captured_all = _stub_query(
        monkeypatch, [{"stop_code": 31424, "avg_delay_min": Decimal("51.7")}]
    )
    rows_all = data.fetch_stop_delays(day, "סופרבוס")
    assert len(rows_all) == 1
    assert "dwh.v_stop_delays" in captured_all["sql"]
    assert "LIMIT" not in captured_all["sql"].upper()
    assert captured_all["params"] == (day, "סופרבוס", "סופרבוס")

    # Explicit limit appends LIMIT %s and passes it.
    captured_lim = _stub_query(
        monkeypatch, [{"stop_code": 31424, "avg_delay_min": Decimal("51.7")}]
    )
    rows_lim = data.fetch_stop_delays(day, "סופרבוס", limit=50)
    assert len(rows_lim) == 1
    assert "LIMIT %s" in captured_lim["sql"]
    assert captured_lim["params"] == (day, "סופרבוס", "סופרבוס", 50)


def test_newest_bus_report_age_min():
    now = datetime(2026, 12, 20, 12, 12, 30, tzinfo=timezone.utc)
    rows = [
        {"vehicle_id": "v1", "timestamp": "2026-12-20T12:00:00Z"},
        {"vehicle_id": "v2", "timestamp": "2026-12-20T12:06:00+00:00"},
        {"vehicle_id": "v3", "timestamp": "not-a-timestamp"},
        {"vehicle_id": "v4", "timestamp": ""},
    ]
    newest, age_min = data.newest_bus_report_age_min(rows, now=now)
    assert newest == datetime(2026, 12, 20, 12, 6, 0, tzinfo=timezone.utc)
    assert age_min == 6.5

    # Future timestamp clamps cleanly to 0.0 instead of negative age.
    future_newest, future_age = data.newest_bus_report_age_min(
        [{"timestamp": "2026-12-20T12:15:00Z"}], now=now
    )
    assert future_newest == datetime(2026, 12, 20, 12, 15, 0, tzinfo=timezone.utc)
    assert future_age == 0.0

    assert data.newest_bus_report_age_min([], now=now) == (None, None)
    assert data.newest_bus_report_age_min([{"timestamp": None}], now=now) == (None, None)


def test_fetch_daily_trends(monkeypatch):
    captured = _stub_query(
        monkeypatch,
        [
            {
                "full_date": date(2026, 12, 15),
                "planned_rides": 3664,
                "stop_coverage_pct": Decimal("41.0"),
                "avg_stop_delay_min": Decimal("10.2"),
                "stop_on_time_pct": Decimal("40.0"),
            },
            {
                "full_date": date(2026, 12, 20),
                "planned_rides": 4004,
                "stop_coverage_pct": Decimal("8.0"),
                "avg_stop_delay_min": Decimal("-1.7"),
                "stop_on_time_pct": Decimal("60.0"),
            },
        ],
    )
    rows = data.fetch_daily_trends("סופרבוס")

    assert len(rows) == 2
    assert "dwh.agg_stop_daily" in captured["sql"]
    assert "analyzed_lines" in captured["sql"]
    complete, incomplete = rows
    assert complete["stop_data_complete"] and complete["avg_stop_delay_min"] == Decimal("10.2")
    # Stop data still being processed by OpenBus is left out instead of showing -1.7 min.
    assert not incomplete["stop_data_complete"]
    assert incomplete["avg_stop_delay_min"] is None and incomplete["stop_on_time_pct"] is None
    assert "lines_all_days" in captured["sql"]
    assert captured["params"] == ("סופרבוס",) * 6


def test_summarize_weekday_vs_weekend():
    rows = [
        {
            "is_weekend": False,
            "planned_rides": 3000,
            "executed_rides": 2850,
            "missed_rides": 150,
            "valid_delay_stops": 100,
            "avg_duration_delta_min": Decimal("14.0"),
            "avg_stop_delay_min": Decimal("12.0"),
        },
        {
            "is_weekend": False,
            "planned_rides": 4000,
            "executed_rides": 3800,
            "missed_rides": 200,
            "valid_delay_stops": 300,
            "avg_duration_delta_min": Decimal("16.0"),
            "avg_stop_delay_min": Decimal("18.0"),
        },
        {
            "is_weekend": False,
            "planned_rides": 0,
            "executed_rides": 0,
            "missed_rides": 0,
            "valid_delay_stops": 0,
            "avg_duration_delta_min": float("nan"),
            "avg_stop_delay_min": float("nan"),
        },
        {
            "is_weekend": True,
            "planned_rides": 1000,
            "executed_rides": 980,
            "missed_rides": 20,
            "valid_delay_stops": 0,
            "avg_duration_delta_min": Decimal("6.0"),
            "avg_stop_delay_min": None,
        },
    ]

    summary = data.summarize_weekday_vs_weekend(rows)
    assert len(summary) == 2

    weekday, weekend = summary
    assert weekday["days"] == 3
    assert weekday["avg_daily_planned"] == 2333
    assert weekday["missed_pct"] == 5.0
    # Weighted by executed rides / valid stop observations, not a mean of daily means.
    assert weekday["avg_duration_delta_min"] == 15.1
    assert weekday["avg_stop_delay_min"] == 16.5

    assert weekend["days"] == 1
    assert weekend["avg_daily_planned"] == 1000
    assert weekend["missed_pct"] == 2.0
    assert weekend["avg_stop_delay_min"] is None

    assert data.summarize_weekday_vs_weekend([]) == []


def test_mask_incomplete_stop_days_is_relative_to_typical_coverage() -> None:
    rows = [{"stop_coverage_pct": c, "avg_stop_delay_min": 5.0} for c in (7.0, 8.0, 9.0, 2.0)]
    rows.append({"stop_coverage_pct": None, "avg_stop_delay_min": None})
    flags = [r["stop_data_complete"] for r in data.mask_incomplete_stop_days(rows)]
    # Median 7.5% -> days under 3.75% are incomplete; low absolute coverage alone is fine.
    assert flags == [True, True, True, False, False]


# -- Route Comparison & Line History Data Layer Tests --


def test_read_snapshot_sets_repeatable_read_and_cleans_up(monkeypatch):
    events = []

    class _FakeCursor:
        def __enter__(self):
            return self

        def __exit__(self, *_a):
            return False

        def execute(self, sql, params=None):
            events.append(("execute", sql, params))

        def fetchall(self):
            return [{"ok": 1}]

    class _FakeConn:
        def set_session(self, **kwargs):
            events.append(("set_session", kwargs))

        def cursor(self, cursor_factory=None):
            return _FakeCursor()

        def rollback(self):
            events.append(("rollback",))

        def close(self):
            events.append(("close",))

    monkeypatch.setattr(data.psycopg2, "connect", lambda **_kw: _FakeConn())

    with data.read_snapshot(statement_timeout_ms=5000) as conn:
        rows = data.query_rows("SELECT 1 AS ok", conn=conn)

    assert rows == [{"ok": 1}]
    assert events[0] == (
        "set_session",
        {"isolation_level": "REPEATABLE READ", "readonly": True, "autocommit": False},
    )
    assert events[1] == ("execute", "SET LOCAL statement_timeout = %s", (5000,))
    assert ("rollback",) in events
    assert events[-1] == ("close",)


def test_search_stops_escapes_wildcards_paginates_and_filters_downstream(monkeypatch):
    rows = [
        {"stop_key": 20353, "name": "HaHagana", "city": "Tel Aviv"},
        {"stop_key": 20354, "name": "HaHagana 2", "city": "Tel Aviv"},
        {"stop_key": 20355, "name": "HaHagana 3", "city": "Tel Aviv"},
    ]
    captured = _stub_query(monkeypatch, rows)
    res = data.search_stops("100%_test", origin=21472, limit=2, offset=4)

    assert len(res["items"]) == 2
    assert res["items"][0] == {"stop_key": 20353, "name": "HaHagana", "city": "Tel Aviv"}
    assert res["next_offset"] == 6
    assert "EXISTS" in captured["sql"]
    assert "%100\\%\\_test%" in captured["params"]
    assert 21472 in captured["params"]

    # Cap limit at 20 and return next_offset=None when fewer rows than limit+1 arrive.
    captured_cap = _stub_query(monkeypatch, [rows[0]])
    res_cap = data.search_stops("20353", limit=99, offset=0)
    assert res_cap["next_offset"] is None
    assert captured_cap["params"][-2:] == (21, 0)


def test_fetch_pair_rides_and_coverage_sql_params(monkeypatch):
    captured = _stub_query(monkeypatch, [{"gtfs_ride_id": 1, "pair_count": 1}])
    rows = data.fetch_pair_rides(21472, 20353, 20261213, 20261220)
    assert len(rows) == 1
    assert "dwh.fact_ride_stop" in captured["sql"]
    assert "pair_count" in captured["sql"]
    assert captured["params"] == (21472, 20353, 20261213, 20261220)

    captured_filtered = _stub_query(monkeypatch, [])
    data.fetch_pair_rides(
        21472, 20353, 20261213, 20261220, line_keys=[43959, 43399], operator_key=16
    )
    assert "ANY(%s)" in captured_filtered["sql"]
    assert captured_filtered["params"] == (21472, 20353, 20261213, 20261220, [43959, 43399], 16)

    captured_cov = _stub_query(
        monkeypatch,
        [
            {
                "date_key": 20261215,
                "line_key": 43959,
                "operator_key": 16,
                "stop_coverage_pct": Decimal("40.0"),
            }
        ],
    )
    cov_rows = data.fetch_line_coverage(20261213, 20261220, [43959, 43399])
    assert len(cov_rows) == 1
    assert "dwh.agg_stop_daily" in captured_cov["sql"]
    assert captured_cov["params"] == (20261213, 20261220, [43959, 43399])
    assert data.fetch_line_coverage(20261213, 20261220, []) == []


def test_fetch_weather_hours_archive_forecast_and_missing_table(monkeypatch):
    start_utc = datetime(2026, 12, 15, 0, 0, tzinfo=timezone.utc)
    end_utc = datetime(2026, 12, 15, 23, 0, tzinfo=timezone.utc)
    hour_utc = datetime(2026, 12, 15, 6, 0, tzinfo=timezone.utc)

    captured = _stub_query(
        monkeypatch,
        [
            {
                "hour_start_utc": hour_utc,
                "precipitation_mm": Decimal("0.7"),
                "source_kind": "archive",
            }
        ],
    )
    archive = data.fetch_weather_hours(21472, start_utc, end_utc, source_kind="archive")
    assert archive is not None and hour_utc in archive
    assert "dwh.weather_hour" in captured["sql"]
    assert captured["params"] == (21472, start_utc, end_utc)

    decision_at = datetime(2026, 12, 15, 5, 30, tzinfo=timezone.utc)
    captured_fc = _stub_query(monkeypatch, [])
    fc = data.fetch_weather_hours(
        21472, start_utc, end_utc, source_kind="forecast", decision_at=decision_at, max_age_min=120
    )
    assert fc == {}
    assert "make_interval(mins => %s)" in captured_fc["sql"]
    assert captured_fc["params"] == (
        21472,
        start_utc,
        end_utc,
        decision_at,
        decision_at,
        120,
        decision_at,
    )

    with pytest.raises(ValueError):
        data.fetch_weather_hours(21472, start_utc, end_utc, source_kind="forecast")

    def raise_missing_table(_sql, _params=None):
        raise psycopg2.errors.UndefinedTable('relation "dwh.weather_hour" does not exist')

    monkeypatch.setattr(data, "query_rows", raise_missing_table)
    assert data.fetch_weather_hours(21472, start_utc, end_utc) is None


def test_latest_completed_date_and_line_history_queries(monkeypatch):
    captured = _stub_query(monkeypatch, [{"latest_date": date(2026, 12, 20)}])
    latest = data.fetch_latest_completed_service_date(today_il=date(2026, 12, 27))
    assert latest == date(2026, 12, 20)
    assert captured["params"] == (date(2026, 12, 27),)

    _stub_query(monkeypatch, [{"latest_date": None}])
    assert data.fetch_latest_completed_service_date(today_il=date(2026, 12, 27)) is None

    captured_lines = _stub_query(
        monkeypatch, [{"line_key": 43959, "operator_key": 16, "line_number": "71"}]
    )
    assert len(data.search_lines("71")) == 1
    assert captured_lines["params"] == ("71", 20)
    assert data.search_lines("   ") == []

    captured_hist = _stub_query(
        monkeypatch,
        [{"planned": 10, "matched": 8, "service_days": 2, "duration_minutes": [95.5, 103.9]}],
    )
    hist = data.fetch_line_history(
        43959, 16, date(2026, 12, 13), date(2026, 12, 20), weekday_num=1, departure_hour=8
    )
    assert hist["planned"] == 10
    assert "percentile_cont(ARRAY[0.50, 0.90])" in captured_hist["sql"]
    assert captured_hist["params"] == (43959, 16, date(2026, 12, 13), date(2026, 12, 20), 1, 8)
