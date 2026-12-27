"""Benchmark query execution plans with and without indexes, written to `docs/performance.md`.

How the comparison works safely on live data:
    1. PostgreSQL: run `EXPLAIN ANALYZE` with the index in place, then open a `SAVEPOINT`,
       drop the index inside the transaction, re-run `EXPLAIN ANALYZE`, and roll back to the
       savepoint. Because the transaction is rolled back, the real index is never lost.
    2. MongoDB: explain the same filter using the normal compound index, then force a full
       collection scan with `.hint([("$natural", 1)])` without dropping any index.

Usage (requires `--profile batch` running):
    python -m scripts.perf_report --date 2026-12-15
"""

from __future__ import annotations

import argparse
import re
from datetime import date
from pathlib import Path

import psycopg2
from pymongo import MongoClient

from batch.quality import date_key
from common import config

REPORT_PATH = Path("docs/performance.md")

PG_CASES = [
    (
        "Missed rides of one line on one day",
        "ix_fact_ride_date_line",
        """SELECT gtfs_ride_id, planned_start FROM dwh.fact_ride
WHERE date_key = %(dk)s AND line_key = %(line)s AND NOT is_executed""",
    ),
    (
        "All missed rides of a day (partial index)",
        "ix_fact_ride_missed",
        """SELECT line_key, count(*) FROM dwh.fact_ride
WHERE date_key = %(dk)s AND NOT is_executed GROUP BY line_key""",
    ),
    (
        "One operator's rides over a date range",
        "ix_fact_ride_operator",
        """SELECT date_key, count(*), avg(duration_delta_min) FROM dwh.fact_ride
WHERE operator_key = %(op)s AND date_key BETWEEN %(dk)s - 7 AND %(dk)s GROUP BY date_key""",
    ),
]


def explain(cursor, sql: str, params: dict) -> str:
    """Run Postgres `EXPLAIN ANALYZE` and return the formatted query plan text."""
    cursor.execute("EXPLAIN (ANALYZE, BUFFERS, COSTS OFF, TIMING ON) " + sql, params)
    return "\n".join(row[0] for row in cursor.fetchall())


def exec_ms(plan: str) -> str:
    """Extract the execution time in milliseconds from a Postgres EXPLAIN plan."""
    match = re.search(r"Execution Time: ([\d.]+) ms", plan)
    return match.group(1) if match else "?"


def top_node(plan: str) -> str:
    """Return the first scan node (e.g. `Index Scan` or `Seq Scan`) from a Postgres plan."""
    for line in plan.splitlines():
        stripped = line.strip().lstrip("->").strip()
        if "Scan" in stripped:
            return stripped.split("  ")[0]
    return plan.splitlines()[0]


def _format_postgres_case_details(
    title: str, sql: str, plan_with_index: str, plan_without_index: str
) -> str:
    return f"""### {title}

```sql
{sql}
```

With the index:

```
{plan_with_index}
```

Without it:

```
{plan_without_index}
```
"""


def postgres_section(day: date) -> list[str]:
    """Benchmark the Postgres warehouse queries with and without each index."""
    conn = psycopg2.connect(
        host=config.DWH_HOST,
        port=config.DWH_PORT,
        dbname=config.DWH_DB,
        user=config.DWH_USER,
        password=config.DWH_PASSWORD,
    )
    lines = ["## PostgreSQL (warehouse)", ""]
    with conn, conn.cursor() as cursor:
        cursor.execute("SELECT count(*) FROM dwh.fact_ride")
        row_count = cursor.fetchone()[0]

        cursor.execute(
            "SELECT line_key, operator_key FROM dwh.fact_ride WHERE date_key = %s "
            "GROUP BY 1, 2 ORDER BY count(*) DESC LIMIT 1",
            (date_key(day),),
        )
        line_key, operator_key = cursor.fetchone()
        params = {"dk": date_key(day), "line": line_key, "op": operator_key}

        lines += [f"`dwh.fact_ride`: {row_count:,} rows. Parameters: {params}.", ""]
        lines += ["| Query | Index | With index | Without index |", "|---|---|---|---|"]
        details: list[str] = []

        for title, index_name, sql in PG_CASES:
            plan_with_index = explain(cursor, sql, params)

            # Drop the index inside a SAVEPOINT so we can measure a full scan safely,
            # then immediately roll back so the index stays intact.
            cursor.execute("SAVEPOINT no_index")
            cursor.execute(f"DROP INDEX dwh.{index_name}")
            plan_without_index = explain(cursor, sql, params)
            cursor.execute("ROLLBACK TO SAVEPOINT no_index")

            lines.append(
                f"| {title} | `{index_name}` "
                f"| {top_node(plan_with_index)}, {exec_ms(plan_with_index)} ms "
                f"| {top_node(plan_without_index)}, {exec_ms(plan_without_index)} ms |"
            )
            details.append(
                _format_postgres_case_details(title, sql, plan_with_index, plan_without_index)
            )

        # Roll back the entire transaction so no DDL changes ever persist.
        conn.rollback()
    conn.close()
    return [*lines, "", *details]


def _extract_mongo_plan_stats(cursor) -> tuple[str, int, int, int]:
    """Return `(leaf_stage, docs_examined, docs_returned, exec_time_ms)` from `.explain()`."""
    plan = cursor.explain()
    exec_stats = plan["executionStats"]
    stage = plan["queryPlanner"]["winningPlan"]
    while "inputStage" in stage:
        stage = stage["inputStage"]
    return (
        stage["stage"],
        exec_stats["totalDocsExamined"],
        exec_stats["nReturned"],
        exec_stats["executionTimeMillis"],
    )


def mongo_section() -> list[str]:
    """Benchmark MongoDB raw-zone lookup with the compound index vs a forced collection scan."""
    collection = MongoClient(config.MONGO_URI)[config.MONGO_RAW_DB]["vehicle_pings"]
    latest = collection.find_one({"line_ref": {"$ne": None}}, sort=[("service_date", -1)])
    if latest is None:
        return ["## MongoDB (raw zone)", "", "No pings loaded yet.", ""]

    query_filter = {"service_date": latest["service_date"], "line_ref": latest["line_ref"]}
    total_docs = collection.estimated_document_count()

    def row(label: str, cursor) -> str:
        stage, examined, returned, ms = _extract_mongo_plan_stats(cursor)
        return f"| {label} | {stage} | {examined:,} | {returned:,} | {ms} ms |"

    return [
        "## MongoDB (raw zone)",
        "",
        f"`transit_raw.vehicle_pings`: {total_docs:,} documents. Filter: `{query_filter}`.",
        "",
        "| Plan | Stage | Docs examined | Returned | Time |",
        "|---|---|---|---|---|",
        row("index `service_date_1_line_ref_1`", collection.find(query_filter)),
        # hint([("$natural", 1)]) forces MongoDB to ignore indexes and scan the whole collection.
        row("forced collection scan", collection.find(query_filter).hint([("$natural", 1)])),
        "",
    ]


INTRO = """# Performance (bonus 9)

Generated by `python -m scripts.perf_report --date {day}` on real data. Every query the
pipeline runs filters by a service date, and the star-schema facts are read by line and
by operator; the indexes below exist for exactly those access paths
([dwh_schema.sql](../docker/postgres/sql/dwh_schema.sql),
[init-users.js](../docker/mongo/init-users.js)).

Reading the numbers: with a few thousand rows a sequential scan is already fast, so the
absolute gain is small - what matters is the plan. With the index the cost grows with the
rows *returned*; without it, with the rows *stored*. One service date is ~4k ride rows for
60 lines; a year for all ~8k lines is in the hundreds of millions, where the difference is
seconds vs. minutes. Note the partial index `ix_fact_ride_missed` only stores missed rides
(~2-4% of rows), so it is tiny and still serves the most common question.
"""


def main() -> None:
    """Generate `docs/performance.md` by benchmarking Postgres and MongoDB for `--date`."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", type=date.fromisoformat, required=True)
    day = parser.parse_args().date
    report_text = "\n".join([INTRO.format(day=day), *postgres_section(day), *mongo_section()])
    REPORT_PATH.parent.mkdir(exist_ok=True)
    REPORT_PATH.write_text(report_text, encoding="utf-8")
    print(f"Wrote {REPORT_PATH}")


if __name__ == "__main__":
    main()
