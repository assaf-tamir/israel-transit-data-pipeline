"""Data quality checks on the Postgres warehouse, run as the final Airflow task.

Each check is a SQL query that returns a single integer: the count of violating rows.
A result of 0 means the check passed; anything above 0 fails the Airflow task so bad
data is caught immediately instead of silently appearing on the dashboard.

The 8 checks cover three categories:
    - Presence (2 checks): `fact_ride` and `agg_line_daily` are non-empty for the day.
    - Reconciliation (2 checks): daily aggregate tables match their underlying fact tables.
    - Plausibility (4 checks): durations, local service-day timestamps, stop delays, and
      GPS distances all stay within expected real-world bounds.
"""

from __future__ import annotations

import logging
from datetime import date

log = logging.getLogger("batch.quality")


def date_key(day: date) -> int:
    """Convert a date to the integer YYYYMMDD key used by `dwh.dim_date`."""
    return int(day.strftime("%Y%m%d"))


# Each entry is `(name, sql)` returning a single violation count (0 = pass).
CHECKS: list[tuple[str, str]] = [
    (
        "fact_ride has rows for the day",
        "SELECT CASE WHEN count(*) = 0 THEN 1 ELSE 0 END "
        "FROM dwh.fact_ride WHERE date_key = %(dk)s",
    ),
    (
        "agg_line_daily has rows for the day",
        "SELECT CASE WHEN count(*) = 0 THEN 1 ELSE 0 END "
        "FROM dwh.agg_line_daily WHERE date_key = %(dk)s",
    ),
    (
        "agg planned/executed match fact_ride per line",
        """
        SELECT count(*) FROM dwh.agg_line_daily a
        FULL JOIN (
            SELECT line_key, count(*) AS planned, count(*) FILTER (WHERE is_executed) AS executed
            FROM dwh.fact_ride WHERE date_key = %(dk)s GROUP BY line_key
        ) f ON f.line_key = a.line_key AND a.date_key = %(dk)s
        WHERE (a.date_key = %(dk)s OR a.date_key IS NULL)
          AND (a.planned_rides IS DISTINCT FROM f.planned
               OR a.executed_rides IS DISTINCT FROM f.executed)
        """,
    ),
    (
        "executed rides have a SIRI ride and a plausible duration",
        """
        SELECT count(*) FROM dwh.fact_ride
        WHERE date_key = %(dk)s AND is_executed
          AND (siri_ride_id IS NULL
               OR actual_duration_min IS NOT NULL AND actual_duration_min NOT BETWEEN 0 AND 600)
        """,
    ),
    (
        "planned rides start on the service day (local time, incl. night tail)",
        """
        SELECT count(*) FROM dwh.fact_ride f JOIN dwh.dim_date d USING (date_key)
        WHERE f.date_key = %(dk)s
          AND (f.planned_start AT TIME ZONE 'Asia/Jerusalem')::date
              NOT BETWEEN d.full_date AND d.full_date + 1
        """,
    ),
    (
        "agg_stop_daily counts match fact_ride_stop",
        """
        SELECT count(*) FROM dwh.agg_stop_daily a
        FULL JOIN (
            SELECT line_key, stop_key,
                   count(*) AS planned,
                   count(*) FILTER (WHERE is_observed) AS observed,
                   count(arrival_delay_min) AS valid_delays
            FROM dwh.fact_ride_stop WHERE date_key = %(dk)s
            GROUP BY line_key, stop_key
        ) f ON f.line_key = a.line_key AND f.stop_key = a.stop_key AND a.date_key = %(dk)s
        WHERE (a.date_key = %(dk)s OR a.date_key IS NULL)
          AND (a.planned_stops IS DISTINCT FROM f.planned
               OR a.observed_stops IS DISTINCT FROM f.observed
               OR a.valid_delay_stops IS DISTINCT FROM f.valid_delays)
        """,
    ),
    (
        "stop arrival delays within plausible bounds",
        """
        SELECT count(*) FROM dwh.fact_ride_stop
        WHERE date_key = %(dk)s
          AND arrival_delay_min IS NOT NULL
          AND arrival_delay_min NOT BETWEEN -30 AND 120
        """,
    ),
    (
        "observed ride stops within GPS distance threshold",
        """
        SELECT count(*) FROM dwh.fact_ride_stop
        WHERE date_key = %(dk)s AND is_observed
          AND (actual_arrival IS NULL OR gps_distance_m > 200)
        """,
    ),
]


def run_checks(conn, day: date) -> list[tuple[str, int]]:
    """Run every check for `day`, log pass/fail, and return `(check_name, violations)` pairs."""
    results: list[tuple[str, int]] = []
    params = {"dk": date_key(day)}
    with conn.cursor() as cursor:
        for name, sql in CHECKS:
            cursor.execute(sql, params)
            violations = int(cursor.fetchone()[0])
            if violations > 0:
                log.error("[FAIL] %s: %d violation(s)", name, violations)
            else:
                log.info("[OK] %s: %d violation(s)", name, violations)
            results.append((name, violations))
    return results
