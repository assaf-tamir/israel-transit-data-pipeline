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

from spark_jobs.warehouse_checks import CHECKS

log = logging.getLogger("batch.quality")


def date_key(day: date) -> int:
    """Convert a date to the integer YYYYMMDD key used by `dwh.dim_date`."""
    return int(day.strftime("%Y%m%d"))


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
