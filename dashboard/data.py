"""Read-only data access layer for the Israel Public Transit Streamlit dashboard.

Queries PostgreSQL (`dwh` schema via `analyst_ro`) for historical planned-vs-actual KPIs,
and Elasticsearch for live bus GPS pings and 5-minute Spark Streaming line speed windows.
Self-contained (no imports from `common/`) so the dashboard runs in its own container.
"""

from __future__ import annotations

import math
import os
import statistics
from contextlib import closing
from datetime import date

import psycopg2
import requests
from dotenv import load_dotenv
from psycopg2.extras import RealDictCursor

# OpenBus Stride fills the nearest GPS point for only a fraction of SIRI stops (~10% on a
# normal day), and for the latest day it is still being filled. Coverage is therefore judged
# relative to the other loaded days: a day below this share of the median coverage is treated
# as incomplete, and its stop delay is left out of averages instead of skewing them.
STOP_COVERAGE_MIN_RATIO = float(os.getenv("STOP_COVERAGE_MIN_RATIO", "0.5"))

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


def query_rows(sql: str, params: tuple | None = None) -> list[dict]:
    """Run a read-only SELECT query against PostgreSQL as `analyst_ro`."""
    with (
        closing(psycopg2.connect(**get_pg_config())) as conn,
        conn.cursor(cursor_factory=RealDictCursor) as cursor,
    ):
        cursor.execute(sql, params)
        return [dict(row) for row in cursor.fetchall()]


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
    service_date: date, operator_name: str | None = None, limit: int = 300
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
        LIMIT %s
    """
    return query_rows(sql, (service_date, operator_name, operator_name, limit))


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

        status = doc.get("traffic_status") or "UNKNOWN"
        cleaned.append(
            {
                "vehicle_id": vehicle_id,
                "operator_name": doc.get("operator_name") or "Unknown",
                "line_number": str(doc.get("line_number") or ""),
                "route_name": doc.get("route_name") or "",
                "velocity_kmh": doc.get("velocity_kmh") or 0,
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


def mask_incomplete_stop_days(rows: list[dict]) -> list[dict]:
    """Blank out stop KPIs of days whose stop coverage is far below the typical day."""
    coverages = sorted(
        float(r["stop_coverage_pct"]) for r in rows if r.get("stop_coverage_pct") is not None
    )
    median = statistics.median(coverages) if coverages else 0.0
    min_coverage = STOP_COVERAGE_MIN_RATIO * median
    for row in rows:
        coverage = row.get("stop_coverage_pct")
        complete = coverage is not None and float(coverage) > 0 and float(coverage) >= min_coverage
        row["stop_data_complete"] = complete
        if not complete:
            row["avg_stop_delay_min"] = None
            row["stop_on_time_pct"] = None
    return rows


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
