"""Read-only data access layer for the Israel Public Transit Streamlit dashboard.

Queries PostgreSQL (`dwh` schema via `analyst_ro`) for historical planned-vs-actual KPIs,
and Elasticsearch for live bus GPS pings and 5-minute Spark Streaming line speed windows.
Self-contained (no imports from `common/`) so the dashboard runs in its own container.
"""

from __future__ import annotations

import logging
import math
import os
from contextlib import closing, contextmanager
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

import psycopg2
import requests
from dotenv import load_dotenv
from psycopg2.extras import RealDictCursor

from dashboard.coverage import STOP_COVERAGE_MIN_RATIO as STOP_COVERAGE_MIN_RATIO
from dashboard.coverage import mask_incomplete_stop_days as mask_incomplete_stop_days

ISRAEL_TZ = ZoneInfo("Asia/Jerusalem")
COMPARE_STATEMENT_TIMEOUT_MS = int(os.getenv("COMPARE_STATEMENT_TIMEOUT_MS", "10000"))
TRANSIT_INDEX = os.getenv("TRANSIT_INDEX", "transit-buses")
LINE_SPEED_INDEX = os.getenv("LINE_SPEED_INDEX", "transit-line-speed")

# Shared ride-weighted duration delta formula so KPI tiles and daily trends always agree.
WEIGHTED_DURATION_DELTA_SQL = """
    round(
        sum(a.avg_duration_delta_min * a.executed_rides)
        / nullif(sum(a.executed_rides) FILTER (WHERE a.avg_duration_delta_min IS NOT NULL), 0),
        1
    )
"""


def _weighted_avg_sql(val_col: str, weight_col: str) -> str:
    return (
        f"round(sum({val_col} * {weight_col}) "
        f"/ nullif(sum({weight_col}) FILTER (WHERE {val_col} IS NOT NULL), 0), 1)"
    )


def get_pg_config() -> dict:
    """Return PostgreSQL connection settings for the read-only `analyst_ro` role."""
    load_dotenv()
    return {
        "host": os.getenv("DWH_HOST", "127.0.0.1"),
        "port": int(os.getenv("DWH_PORT", "5434")),
        "dbname": os.getenv("DWH_DB", "transit_dwh"),
        "user": os.getenv("DWH_ANALYST_USER", "analyst_ro"),
        "password": os.getenv("DWH_ANALYST_PASSWORD", "analyst_dev_password"),
    }


def get_es_url() -> str:
    """Return the Elasticsearch base URL without a trailing slash."""
    load_dotenv()
    return os.getenv("ES_URL", "http://127.0.0.1:9200").rstrip("/")


def query_rows(sql: str, params: tuple | None = None, conn=None) -> list[dict]:
    """Run a read-only SELECT query against PostgreSQL as `analyst_ro`."""
    if conn is not None:
        with conn.cursor(cursor_factory=RealDictCursor) as cursor:
            cursor.execute(sql, params)
            return [dict(row) for row in cursor.fetchall()]

    with (
        closing(
            psycopg2.connect(
                **get_pg_config(),
                options=f"-c statement_timeout={COMPARE_STATEMENT_TIMEOUT_MS}",
            )
        ) as own_conn,
        own_conn.cursor(cursor_factory=RealDictCursor) as cursor,
    ):
        cursor.execute(sql, params)
        return [dict(row) for row in cursor.fetchall()]


def _run_query(sql: str, params: tuple | None = None, conn=None) -> list[dict]:
    """Call `query_rows` without passing `conn` when None so 2-arg test stubs stay compatible."""
    if conn is None:
        return query_rows(sql, params)
    return query_rows(sql, params, conn=conn)


@contextmanager
def read_snapshot(statement_timeout_ms: int = COMPARE_STATEMENT_TIMEOUT_MS):
    """Open a single read-only REPEATABLE READ connection for consistent multi-query reads."""
    timeout_ms = max(0, int(statement_timeout_ms))
    conn = psycopg2.connect(**get_pg_config())
    try:
        conn.set_session(isolation_level="REPEATABLE READ", readonly=True, autocommit=False)
        with conn.cursor() as cursor:
            cursor.execute("SET LOCAL statement_timeout = %s", (timeout_ms,))
        yield conn
    finally:
        try:
            conn.rollback()
        finally:
            conn.close()


def _escape_like(text: str) -> str:
    """Escape SQL LIKE wildcards so literal user input cannot match arbitrary text."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


# -- Postgres Queries --


def fetch_available_dates() -> list[date]:
    """Return service dates that already have data in `dwh.agg_line_daily`."""
    sql = """
        SELECT d.full_date
        FROM dwh.dim_date d
        WHERE EXISTS (SELECT 1 FROM dwh.agg_line_daily a WHERE a.date_key = d.date_key)
        ORDER BY d.full_date DESC
    """
    return [row["full_date"] for row in query_rows(sql)]


def fetch_daily_kpis(service_date: date, operator_name: str | None = None) -> dict:
    """Return top-level daily KPIs, optionally filtered by operator."""
    sql = f"""
        SELECT
            COALESCE(SUM(a.planned_rides), 0) AS planned_rides,
            COALESCE(SUM(a.executed_rides), 0) AS executed_rides,
            COALESCE(SUM(a.missed_rides), 0) AS missed_rides,
            ROUND(
                100.0 * COALESCE(SUM(a.missed_rides), 0) / NULLIF(SUM(a.planned_rides), 0), 2
            ) AS missed_pct,
            {WEIGHTED_DURATION_DELTA_SQL} AS avg_duration_delta_min,
            COUNT(DISTINCT a.line_key) AS analyzed_lines
        FROM dwh.agg_line_daily a
        JOIN dwh.dim_date d USING (date_key)
        JOIN dwh.dim_operator o USING (operator_key)
        WHERE d.full_date = %s
          AND (%s IS NULL OR o.operator_name = %s)
    """
    rows = query_rows(sql, (service_date, operator_name, operator_name))
    return rows[0] if rows else {}


def fetch_operator_ranking(service_date: date) -> list[dict]:
    """Fetch operator performance for a service date from `dwh.v_operator_daily`."""
    sql = """
        SELECT operator_name, planned_rides, missed_rides, missed_pct, avg_duration_delta_min
        FROM dwh.v_operator_daily
        WHERE full_date = %s
        ORDER BY missed_pct DESC, planned_rides DESC
    """
    return query_rows(sql, (service_date,))


def fetch_worst_lines(
    service_date: date, operator_name: str | None = None, limit: int = 15
) -> list[dict]:
    """Fetch worst-performing lines (>= 5 planned rides) from `dwh.v_worst_lines`."""
    sql = """
        SELECT operator_name, line_number, route_name, planned_rides,
               missed_rides, missed_pct, avg_duration_delta_min, avg_speed_kmh
        FROM dwh.v_worst_lines
        WHERE full_date = %s
          AND (%s IS NULL OR operator_name = %s)
        ORDER BY missed_pct DESC, missed_rides DESC
        LIMIT %s
    """
    return query_rows(sql, (service_date, operator_name, operator_name, limit))


def fetch_hourly_breakdown(service_date: date, operator_name: str | None = None) -> list[dict]:
    """Aggregate planned/missed rides and duration delta by local start hour."""
    sql = """
        SELECT
            f.planned_start_hour AS hour,
            COUNT(*) AS planned_rides,
            SUM(CASE WHEN NOT f.is_executed THEN 1 ELSE 0 END) AS missed_rides,
            ROUND(
                100.0 * SUM(CASE WHEN NOT f.is_executed THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2
            ) AS missed_pct,
            ROUND(
                AVG(f.duration_delta_min) FILTER (WHERE f.is_executed AND NOT f.duration_outlier), 1
            ) AS avg_duration_delta_min
        FROM dwh.fact_ride f
        JOIN dwh.dim_date d USING (date_key)
        JOIN dwh.dim_operator o USING (operator_key)
        WHERE d.full_date = %s
          AND (%s IS NULL OR o.operator_name = %s)
        GROUP BY f.planned_start_hour
        ORDER BY f.planned_start_hour
    """
    return query_rows(sql, (service_date, operator_name, operator_name))


def fetch_stop_delays(
    service_date: date, operator_name: str | None = None, limit: int | None = None
) -> list[dict]:
    """Return stop-level arrival delay aggregates from `dwh.v_stop_delays`."""
    sql = """
        SELECT operator_name, line_number, route_name, stop_code, stop_name, city,
               lat, lon, planned_stops, observed_stops, valid_delay_stops,
               avg_delay_min, p90_delay_min, on_time_pct, late_5m_pct
        FROM dwh.v_stop_delays
        WHERE full_date = %s
          AND (%s IS NULL OR operator_name = %s)
        ORDER BY avg_delay_min DESC NULLS LAST, valid_delay_stops DESC
    """
    params: list = [service_date, operator_name, operator_name]
    if limit is not None:
        sql += "        LIMIT %s\n"
        params.append(limit)
    return query_rows(sql, tuple(params))


def fetch_daily_trends(operator_name: str | None = None) -> list[dict]:
    """Return multi-day ride and stop-delay KPIs across all loaded service dates."""
    sql = f"""
        WITH line_daily AS (
            SELECT a.date_key,
                   count(DISTINCT a.line_key)::int AS analyzed_lines,
                   sum(a.planned_rides)::int AS planned_rides,
                   sum(a.executed_rides)::int AS executed_rides,
                   sum(a.missed_rides)::int AS missed_rides,
                   round(
                       100.0 * sum(a.missed_rides) / nullif(sum(a.planned_rides), 0), 2
                   ) AS missed_pct,
                   {WEIGHTED_DURATION_DELTA_SQL} AS avg_duration_delta_min
            FROM dwh.agg_line_daily a
            JOIN dwh.dim_operator o USING (operator_key)
            WHERE (%s IS NULL OR o.operator_name = %s)
            GROUP BY a.date_key
        ),
        stop_daily AS (
            SELECT s.date_key,
                   round(
                       100.0 * sum(s.observed_stops) / nullif(sum(s.planned_stops), 0), 1
                   ) AS stop_coverage_pct,
                   sum(s.valid_delay_stops)::int AS valid_delay_stops,
                   {_weighted_avg_sql("s.avg_delay_min", "s.valid_delay_stops")}
                       AS avg_stop_delay_min,
                   {_weighted_avg_sql("s.on_time_pct", "s.valid_delay_stops")}
                       AS stop_on_time_pct
            FROM dwh.agg_stop_daily s
            JOIN dwh.dim_operator o USING (operator_key)
            WHERE (%s IS NULL OR o.operator_name = %s)
            GROUP BY s.date_key
        ),
        line_set AS (
            -- Distinct lines over all days: equal to the daily maximum when every day covers
            -- the same line set (weekends only run a subset of it), larger when sets differ.
            SELECT count(DISTINCT a.line_key)::int AS lines_all_days
            FROM dwh.agg_line_daily a
            JOIN dwh.dim_operator o USING (operator_key)
            WHERE (%s IS NULL OR o.operator_name = %s)
        )
        SELECT d.full_date, d.day_name, d.is_weekend,
               l.analyzed_lines, ls.lines_all_days,
               l.planned_rides, l.executed_rides, l.missed_rides,
               l.missed_pct, l.avg_duration_delta_min,
               st.stop_coverage_pct, coalesce(st.valid_delay_stops, 0) AS valid_delay_stops,
               st.avg_stop_delay_min, st.stop_on_time_pct
        FROM line_daily l
        JOIN dwh.dim_date d USING (date_key)
        LEFT JOIN stop_daily st USING (date_key)
        CROSS JOIN line_set ls
        ORDER BY d.full_date
    """
    rows = query_rows(sql, (operator_name,) * 6)
    return mask_incomplete_stop_days(rows)


# -- Route Comparison & Line History Queries --


def fetch_latest_completed_service_date(today_il: date | None = None, conn=None) -> date | None:
    """Return the latest service date in `dwh.agg_line_daily` strictly before today in Israel."""
    cutoff = today_il or datetime.now(ISRAEL_TZ).date()
    sql = """
        SELECT max(d.full_date) AS latest_date
        FROM dwh.agg_line_daily a
        JOIN dwh.dim_date d USING (date_key)
        WHERE d.full_date < %s
    """
    rows = _run_query(sql, (cutoff,), conn=conn)
    if not rows:
        return None
    return rows[0].get("latest_date")


def search_stops(
    q: str,
    origin: int | None = None,
    limit: int = 5,
    offset: int = 0,
    conn=None,
) -> dict:
    """Search stops by code, name or city, optionally limited to stops downstream of `origin`."""
    query_text = (q or "").strip()
    page_limit = max(1, min(int(limit), 20))
    page_offset = max(0, int(offset))

    conditions: list[str] = []
    params: list = []

    if query_text:
        pattern = f"%{_escape_like(query_text)}%"
        conditions.append(
            "(s.stop_key::text = %s "
            "OR s.stop_name ILIKE %s ESCAPE '\\' "
            "OR coalesce(s.city, '') ILIKE %s ESCAPE '\\')"
        )
        params.extend([query_text, pattern, pattern])

    if origin is not None:
        origin_key = int(origin)
        conditions.append("s.stop_key <> %s")
        conditions.append(
            "EXISTS ("
            "SELECT 1 FROM dwh.fact_ride_stop a "
            "JOIN dwh.fact_ride_stop b USING (gtfs_ride_id, date_key, line_key, operator_key) "
            "WHERE a.stop_key = %s AND b.stop_key = s.stop_key "
            "AND a.stop_sequence < b.stop_sequence"
            ")"
        )
        params.extend([origin_key, origin_key])

    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    order_clause = (
        "ORDER BY (s.stop_key::text = %s) DESC, s.stop_name, s.stop_key"
        if query_text
        else "ORDER BY s.stop_name, s.stop_key"
    )
    if query_text:
        params.append(query_text)

    params.extend([page_limit + 1, page_offset])
    sql = f"""
        SELECT s.stop_key, s.stop_name AS name, coalesce(s.city, '') AS city
        FROM dwh.dim_stop s
        {where_clause}
        {order_clause}
        LIMIT %s OFFSET %s
    """
    rows = _run_query(sql, tuple(params), conn=conn)
    has_more = len(rows) > page_limit
    items = [
        {
            "stop_key": int(row["stop_key"]),
            "name": row.get("name") or row.get("stop_name") or "",
            "city": row.get("city") or "",
        }
        for row in rows[:page_limit]
    ]
    return {
        "items": items,
        "next_offset": page_offset + page_limit if has_more else None,
    }


def fetch_pair_rides(
    origin: int,
    destination: int,
    date_from_key: int,
    date_to_key: int,
    line_keys: list[int] | None = None,
    operator_key: int | None = None,
    conn=None,
) -> list[dict]:
    """Fetch planned rides passing `origin` before `destination` (Query A)."""
    extra_filters: list[str] = []
    params: list = [int(origin), int(destination), int(date_from_key), int(date_to_key)]

    if line_keys is not None:
        if not line_keys:
            return []
        extra_filters.append("AND a.line_key = ANY(%s)")
        params.append([int(k) for k in line_keys])

    if operator_key is not None:
        extra_filters.append("AND a.operator_key = %s")
        params.append(int(operator_key))

    filter_sql = ("\n          " + "\n          ".join(extra_filters)) if extra_filters else ""
    sql = f"""
        WITH pairs AS (
            SELECT a.gtfs_ride_id, a.line_key, a.operator_key, a.date_key,
                   a.stop_sequence AS board_seq, b.stop_sequence AS exit_seq,
                   a.planned_arrival AS board_at, b.planned_arrival AS exit_at,
                   a.actual_arrival AS board_seen, b.actual_arrival AS exit_seen,
                   a.arrival_delay_min AS board_delay, b.arrival_delay_min AS exit_delay,
                   count(*) OVER (PARTITION BY a.gtfs_ride_id) AS pair_count
            FROM dwh.fact_ride_stop a
            JOIN dwh.fact_ride_stop b USING (gtfs_ride_id, date_key, line_key, operator_key)
            WHERE a.stop_key = %s AND b.stop_key = %s
              AND a.stop_sequence < b.stop_sequence
              AND a.date_key BETWEEN %s AND %s{filter_sql}
        )
        SELECT p.*, r.is_executed, d.full_date, d.day_of_week,
               l.line_number, l.route_name, l.route_direction, o.operator_name
        FROM pairs p
        JOIN dwh.fact_ride r USING (gtfs_ride_id, date_key, line_key, operator_key)
        JOIN dwh.dim_date d USING (date_key)
        JOIN dwh.dim_line l USING (line_key)
        JOIN dwh.dim_operator o ON o.operator_key = p.operator_key
        ORDER BY p.date_key, p.line_key, p.board_at, p.gtfs_ride_id, p.board_seq, p.exit_seq
    """
    return _run_query(sql, tuple(params), conn=conn)


def fetch_line_coverage(
    date_from_key: int,
    date_to_key: int,
    line_keys: list[int],
    conn=None,
) -> list[dict]:
    """Fetch daily stop coverage per `(operator_key, line_key)` before time filtering (Query B)."""
    if not line_keys:
        return []
    sql = """
        SELECT date_key, line_key, operator_key,
               round(100.0 * sum(observed_stops) / nullif(sum(planned_stops), 0), 1)
                   AS stop_coverage_pct
        FROM dwh.agg_stop_daily
        WHERE date_key BETWEEN %s AND %s AND line_key = ANY(%s)
        GROUP BY date_key, line_key, operator_key
    """
    params = (int(date_from_key), int(date_to_key), [int(k) for k in line_keys])
    return _run_query(sql, params, conn=conn)


def _is_missing_weather_error(exc: Exception) -> bool:
    if isinstance(exc, (psycopg2.errors.UndefinedTable, psycopg2.errors.InsufficientPrivilege)):
        return True
    if getattr(exc, "pgcode", None) in ("42P01", "42501"):
        return True
    return isinstance(exc, psycopg2.ProgrammingError) and "does not exist" in str(exc).lower()


def fetch_weather_hours(
    stop_key: int,
    start_utc: datetime,
    end_utc: datetime,
    source_kind: str = "archive",
    decision_at: datetime | None = None,
    max_age_min: int = int(os.getenv("WEATHER_FORECAST_MAX_AGE_MIN", "120")),
    conn=None,
) -> dict | None:
    """Fetch latest deduplicated hourly weather per UTC hour for `stop_key`, or None if absent."""
    if source_kind not in ("archive", "forecast"):
        raise ValueError(f"Unsupported weather source_kind: {source_kind}")

    if source_kind == "archive":
        sql = """
            SELECT DISTINCT ON (h.hour_start_utc)
                   h.hour_start_utc, h.precipitation_mm, h.probability_pct,
                   h.fetched_at, h.model_run_at, h.source_kind, m.site_key
            FROM dwh.stop_weather_site m
            JOIN dwh.weather_hour h ON h.site_key = m.site_key
            WHERE m.stop_key = %s
              AND h.source_kind = 'archive'
              AND h.hour_start_utc >= %s AND h.hour_start_utc <= %s
            ORDER BY h.hour_start_utc, h.fetched_at DESC
        """
        params: tuple = (int(stop_key), start_utc, end_utc)
    else:
        if decision_at is None:
            raise ValueError("decision_at is required for forecast weather lookup")
        sql = """
            SELECT DISTINCT ON (h.hour_start_utc)
                   h.hour_start_utc, h.precipitation_mm, h.probability_pct,
                   h.fetched_at, h.model_run_at, h.source_kind, m.site_key
            FROM dwh.stop_weather_site m
            JOIN dwh.weather_hour h ON h.site_key = m.site_key
            WHERE m.stop_key = %s
              AND h.source_kind = 'forecast'
              AND h.hour_start_utc >= %s AND h.hour_start_utc <= %s
              AND h.fetched_at <= %s
              AND h.fetched_at >= %s - make_interval(mins => %s)
              AND (h.model_run_at IS NULL OR h.model_run_at <= %s)
            ORDER BY h.hour_start_utc, h.fetched_at DESC
        """
        params = (
            int(stop_key),
            start_utc,
            end_utc,
            decision_at,
            decision_at,
            int(max_age_min),
            decision_at,
        )

    use_savepoint = conn is not None and hasattr(conn, "cursor")
    if use_savepoint:
        with conn.cursor() as cursor:
            cursor.execute("SAVEPOINT weather_lookup")
    try:
        rows = _run_query(sql, params, conn=conn)
    except psycopg2.Error as exc:
        if use_savepoint:
            with conn.cursor() as cursor:
                cursor.execute("ROLLBACK TO SAVEPOINT weather_lookup")
                cursor.execute("RELEASE SAVEPOINT weather_lookup")
        if _is_missing_weather_error(exc):
            return None
        raise
    else:
        if use_savepoint:
            with conn.cursor() as cursor:
                cursor.execute("RELEASE SAVEPOINT weather_lookup")

    return {row["hour_start_utc"]: row for row in rows}


def fetch_optional_weather(origin: int, start: date, end: date, conn) -> dict | None:
    """An unavailable archive must not prevent a comparison of loaded rides."""
    try:
        return fetch_weather_hours(
            origin,
            datetime.combine(start - timedelta(days=1), time.min, tzinfo=timezone.utc),
            datetime.combine(end + timedelta(days=2), time.max, tzinfo=timezone.utc),
            source_kind="archive",
            conn=conn,
        )
    except psycopg2.Error as exc:
        logging.getLogger(__name__).warning("Weather lookup failed: %s", type(exc).__name__)
        return None


def search_lines(number: str, limit: int = 20, conn=None) -> list[dict]:
    """Look up route variants matching a printed line number (text)."""
    line_text = (number or "").strip()
    if not line_text:
        return []
    row_limit = max(1, min(int(limit), 50))
    sql = """
        SELECT l.line_key, l.operator_key, o.operator_name,
               l.line_number, l.route_name, l.route_direction
        FROM dwh.dim_line l
        JOIN dwh.dim_operator o USING (operator_key)
        WHERE l.line_number = %s
        ORDER BY o.operator_name, l.route_name, l.route_direction, l.line_key
        LIMIT %s
    """
    return _run_query(sql, (line_text, row_limit), conn=conn)


def fetch_line_info(line_key: int, operator_key: int, conn=None) -> dict | None:
    """Return metadata for one `(line_key, operator_key)` variant, or None if not found."""
    sql = """
        SELECT l.line_key, l.operator_key, o.operator_name,
               l.line_number, l.route_name, l.route_direction
        FROM dwh.dim_line l
        JOIN dwh.dim_operator o USING (operator_key)
        WHERE l.line_key = %s AND l.operator_key = %s
        LIMIT 1
    """
    rows = _run_query(sql, (int(line_key), int(operator_key)), conn=conn)
    return rows[0] if rows else None


def fetch_line_history(
    line_key: int,
    operator_key: int,
    history_from: date,
    history_to: date,
    weekday_num: int | None,
    departure_hour: int,
    conn=None,
) -> dict:
    """Aggregate full-route history for one line variant (telegram-bot.md Section 5 SQL)."""
    weekday_filter = "AND d.day_of_week = %s " if weekday_num is not None else ""
    sql = f"""
        SELECT count(*) AS planned,
               count(*) FILTER (WHERE r.is_executed) AS matched,
               count(DISTINCT r.date_key) AS service_days,
               count(r.actual_duration_min) FILTER (WHERE r.is_executed AND NOT r.duration_outlier)
                   AS duration_samples,
               count(DISTINCT r.date_key) FILTER (
                   WHERE r.is_executed AND NOT r.duration_outlier
                     AND r.actual_duration_min IS NOT NULL
               ) AS duration_days,
               percentile_cont(ARRAY[0.50, 0.90])
                   WITHIN GROUP (ORDER BY r.actual_duration_min::double precision)
                   FILTER (WHERE r.is_executed AND NOT r.duration_outlier
                           AND r.actual_duration_min IS NOT NULL) AS duration_minutes,
               max(d.full_date) AS last_service_date
        FROM dwh.fact_ride r
        JOIN dwh.dim_date d USING (date_key)
        WHERE r.line_key = %s AND r.operator_key = %s
          AND d.full_date BETWEEN %s AND %s
          {weekday_filter}AND r.planned_start_hour = %s
    """
    if weekday_num is not None:
        params: tuple = (
            int(line_key),
            int(operator_key),
            history_from,
            history_to,
            int(weekday_num),
            int(departure_hour),
        )
    else:
        params = (
            int(line_key),
            int(operator_key),
            history_from,
            history_to,
            int(departure_hour),
        )
    rows = _run_query(sql, params, conn=conn)
    return rows[0] if rows else {}


# -- Elasticsearch Queries --


def _search_elasticsearch(index_name: str, body: dict, es_url: str | None = None) -> list[dict]:
    """Run an Elasticsearch `_search` request and return matching `_source` documents."""
    base_url = (es_url or get_es_url()).rstrip("/")
    try:
        response = requests.post(f"{base_url}/{index_name}/_search", json=body, timeout=5)
        if response.status_code == 404:
            return []
        response.raise_for_status()
    except requests.RequestException:
        return []
    return [hit.get("_source", {}) for hit in response.json().get("hits", {}).get("hits", [])]


def fetch_live_buses(
    limit: int = 500, operator_name: str | None = None, es_url: str | None = None
) -> list[dict]:
    """Fetch recent bus GPS pings from Elasticsearch and keep the latest ping per vehicle."""
    query = {"term": {"operator_name": operator_name}} if operator_name else {"match_all": {}}
    body = {"size": limit, "sort": [{"timestamp": {"order": "desc"}}], "query": query}
    return deduplicate_latest_buses(_search_elasticsearch(TRANSIT_INDEX, body, es_url=es_url))


def fetch_live_line_speeds(limit: int = 50, es_url: str | None = None) -> list[dict]:
    """Fetch recent 5-minute Spark Streaming line speed metrics from Elasticsearch."""
    body = {"size": limit, "sort": [{"window_end": {"order": "desc"}}]}
    return _search_elasticsearch(LINE_SPEED_INDEX, body, es_url=es_url)


# -- Map & Summary Helpers --

STATUS_COLORS_RGB = {
    "FLOWING": [34, 197, 94, 200],
    "CONGESTED": [249, 115, 22, 200],
    "STOPPED": [239, 68, 68, 200],
}
DELAY_COLORS_RGB = {
    "ON_TIME": [34, 197, 94],  # <= 5 min
    "MODERATE": [245, 158, 11],  # 5 - 15 min
    "SEVERE": [239, 68, 68],  # > 15 min
}
DEFAULT_COLOR_RGB = [148, 163, 184, 180]


def status_to_rgb(status: str | None) -> list[int]:
    """Map `traffic_status` to an RGBA color for PyDeck rendering."""
    return STATUS_COLORS_RGB.get(status.upper(), DEFAULT_COLOR_RGB) if status else DEFAULT_COLOR_RGB


def delay_to_rgb(avg_delay_min: float | None) -> list[int]:
    """Map average stop arrival delay (minutes) to an RGB color for PyDeck."""
    if avg_delay_min is None:
        return DEFAULT_COLOR_RGB
    delay = float(avg_delay_min)
    if delay <= 5.0:
        return DELAY_COLORS_RGB["ON_TIME"]
    if delay <= 15.0:
        return DELAY_COLORS_RGB["MODERATE"]
    return DELAY_COLORS_RGB["SEVERE"]


def line_location_url(location) -> str | None:
    """Build a Google Maps link for the mean GPS position of a line during a 5-minute window."""
    if not isinstance(location, dict):
        return None
    try:
        lat, lon = float(location["lat"]), float(location["lon"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    return f"https://www.google.com/maps/search/?api=1&query={lat:.5f},{lon:.5f}"


def newest_bus_report_age_min(
    rows: list[dict], now: datetime | None = None
) -> tuple[datetime | None, float | None]:
    """Return `(newest_timestamp_utc, age_minutes)` across bus GPS rows, or `(None, None)`."""
    newest: datetime | None = None
    for row in rows:
        raw = row.get("timestamp")
        if not raw:
            continue
        if isinstance(raw, datetime):
            ts = raw
        else:
            text = str(raw).strip()
            if not text:
                continue
            try:
                ts = datetime.fromisoformat(text.replace("Z", "+00:00"))
            except ValueError:
                continue
        ts = ts.replace(tzinfo=timezone.utc) if ts.tzinfo is None else ts.astimezone(timezone.utc)
        if newest is None or ts > newest:
            newest = ts

    if newest is None:
        return None, None

    ref_now = now or datetime.now(timezone.utc)
    ref_now = (
        ref_now.replace(tzinfo=timezone.utc)
        if ref_now.tzinfo is None
        else ref_now.astimezone(timezone.utc)
    )
    age_min = max(0.0, round((ref_now - newest).total_seconds() / 60.0, 1))
    return newest, age_min


def deduplicate_latest_buses(hits: list[dict]) -> list[dict]:
    """Keep the newest valid GPS point per `vehicle_id` and flatten coordinates for PyDeck."""
    seen: set[str] = set()
    cleaned = []
    for doc in hits:
        location = doc.get("location") or {}
        lat, lon = location.get("lat"), location.get("lon")
        if lat is None or lon is None:
            continue

        vehicle_id = str(doc.get("vehicle_id") or doc.get("event_id") or "")
        if vehicle_id:
            if vehicle_id in seen:
                continue
            seen.add(vehicle_id)

        speed = doc.get("velocity_kmh")
        status = (doc.get("traffic_status") or "UNKNOWN") if speed is not None else "UNKNOWN"
        cleaned.append(
            {
                "vehicle_id": vehicle_id,
                "operator_name": doc.get("operator_name") or "Unknown",
                "line_number": str(doc.get("line_number") or ""),
                "route_name": doc.get("route_name") or "",
                "velocity_kmh": speed,
                "speed_label": "לא דווחה" if speed is None else f'{speed:g} קמ"ש',
                "traffic_status": status,
                "timestamp": doc.get("timestamp") or "",
                "lat": float(lat),
                "lon": float(lon),
                "color": status_to_rgb(status),
            }
        )
    return cleaned


def _round1(value) -> float | None:
    return None if value is None else round(float(value), 1)


def prepare_stop_map_rows(rows: list[dict]) -> list[dict]:
    """Convert stop-delay query rows (with Postgres Decimals) into PyDeck-ready records."""
    prepared = []
    for row in rows:
        lat, lon = row.get("lat"), row.get("lon")
        if lat is None or lon is None:
            continue

        raw_delay = row.get("avg_delay_min")
        avg_delay = _round1(raw_delay)
        radius = int(min(500, max(120, 120 + max(avg_delay or 0.0, 0.0) * 8)))
        prepared.append(
            {
                "operator_name": row.get("operator_name") or "",
                "line_number": str(row.get("line_number") or ""),
                "stop_code": row.get("stop_code"),
                "stop_name": row.get("stop_name") or "",
                "city": row.get("city") or "",
                "lat": float(lat),
                "lon": float(lon),
                "valid_delay_stops": int(row.get("valid_delay_stops") or 0),
                "avg_delay_min": avg_delay,
                "p90_delay_min": _round1(row.get("p90_delay_min")),
                "on_time_pct": _round1(row.get("on_time_pct")),
                "color": delay_to_rgb(raw_delay),
                "radius": radius,
            }
        )
    return prepared


def weighted_mean(rows: list[dict], value_key: str, weight_key: str) -> float | None:
    """Compute a volume-weighted average across rows, ignoring missing or non-finite entries."""
    total_weight = weighted_sum = 0.0
    for row in rows:
        val, weight = row.get(value_key), row.get(weight_key)
        if val is None or weight is None:
            continue
        v, w = float(val), float(weight)
        if math.isfinite(v) and math.isfinite(w) and w > 0:
            total_weight += w
            weighted_sum += v * w
    return round(weighted_sum / total_weight, 1) if total_weight else None


def summarize_weekday_vs_weekend(rows: list[dict]) -> list[dict]:
    """Aggregate daily trend rows into Weekday (Sun-Thu) vs. Weekend (Fri-Sat) buckets."""
    groups = (
        ("ימי חול (א׳–ה׳)", [row for row in rows if not row.get("is_weekend")]),
        ("סוף שבוע (שישי–שבת)", [row for row in rows if row.get("is_weekend")]),
    )
    summary = []
    for label, group in groups:
        if not group:
            continue
        days = len(group)
        planned = sum(int(row.get("planned_rides") or 0) for row in group)
        missed = sum(int(row.get("missed_rides") or 0) for row in group)
        # Ride-weighted averages so a low-volume Friday does not equal a full Sunday.
        summary.append(
            {
                "period_type": label,
                "days": days,
                "avg_daily_planned": round(planned / days),
                "missed_pct": round(100.0 * missed / planned, 2) if planned else 0.0,
                "avg_duration_delta_min": weighted_mean(
                    group, "avg_duration_delta_min", "executed_rides"
                ),
                "avg_stop_delay_min": weighted_mean(
                    group, "avg_stop_delay_min", "valid_delay_stops"
                ),
            }
        )
    return summary
