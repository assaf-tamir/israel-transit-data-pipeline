"""Command-line entry point for the daily batch tasks triggered by Airflow.

Each subcommand corresponds to one step in the Airflow DAG:
    1. load-pings  Read raw GPS NDJSON landing files and upsert them into MongoDB.
    2. extract     Find the busiest bus lines for that day and pull planned/actual
                   rides, routes, and stop-level schedules from the OpenBus API.
    3. check       Run data-quality SQL checks on the Postgres data warehouse.

Example usage:
    python -m batch.cli load-pings --date 2026-12-15
    python -m batch.cli extract    --date 2026-12-15
    python -m batch.cli check      --date 2026-12-15
    python -m batch.cli top-lines  --date 2026-12-19   # fixed line set for BATCH_LINE_REFS

If `--date` is omitted, yesterday in Israel local time is used. Every step is
idempotent, so retrying a task or re-running a past day is always safe.
"""

from __future__ import annotations

import argparse
import logging
from collections import Counter
from collections.abc import Iterable
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path

import psycopg2
from pymongo import MongoClient
from pymongo.database import Database

from batch import openbus, quality, raw_zone
from common import config
from common.http import http_session

log = logging.getLogger("batch.cli")


def raw_db() -> Database:
    """Connect to the MongoDB raw-zone (Bronze) database."""
    return MongoClient(config.MONGO_URI)[config.MONGO_RAW_DB]


def load_pings(day: date) -> None:
    """Load one service day of streamed GPS pings from landing files into MongoDB."""
    files = raw_zone.landing_files(Path(config.LANDING_DIR), config.TRANSIT_TOPIC, day)
    stats: Counter[str] = Counter()
    docs = list(raw_zone.read_pings(files, day, stats))
    raw_zone.upsert_many(raw_db()["vehicle_pings"], docs)
    log.info("Pings for %s from %d landing file(s): %s", day, len(files), dict(stats))


def siri_rides_of_plan(siri_rows: Iterable[dict], plan_ids: set[int]) -> list[dict]:
    """SIRI rides that belong to this service day's plan.

    The actual-rides window overlaps the next day by the night tail, so the same SIRI ride
    is fetched for two service days. Raw docs are keyed by ride id, so storing it under both
    days would let the later run overwrite `service_date` and drop the ride from the earlier
    day (counted as missed on a re-run). Unmatched rides are never used downstream.
    """
    return [
        r
        for r in siri_rows
        if r.get("gtfs_ride_id") in plan_ids or r.get("route_gtfs_ride_id") in plan_ids
    ]


def analysed_lines(day: date, db: Database) -> list[int]:
    """A fixed line set (BATCH_LINE_REFS) keeps days comparable; else the day's busiest."""
    if config.BATCH_LINE_REFS:
        log.info("Analysing the fixed set of %d lines", len(config.BATCH_LINE_REFS))
        return list(config.BATCH_LINE_REFS)
    lines = raw_zone.top_lines(db["vehicle_pings"], day, config.BATCH_MAX_LINES)
    log.info("Analysing the %d busiest lines of %s", len(lines), day)
    return lines


def _collect_stop_ride_ids(
    planned_rides: list[dict],
    actual_rides: list[dict],
    stop_lines: set[int],
) -> tuple[list[int], list[int]]:
    """Collect sorted GTFS and SIRI ride IDs that belong to the selected stop-analysis lines."""
    gtfs_ride_ids = {
        int(ride["id"])
        for ride in planned_rides
        if ride.get("id") is not None and ride.get("gtfs_route__line_ref") in stop_lines
    }
    siri_ride_ids = {
        int(ride["id"])
        for ride in actual_rides
        if ride.get("id") is not None
        and (
            ride.get("gtfs_ride_id") in gtfs_ride_ids
            or ride.get("route_gtfs_ride_id") in gtfs_ride_ids
        )
    }
    return sorted(gtfs_ride_ids), sorted(siri_ride_ids)


def extract(day: date) -> None:
    """Extract planned/actual rides, routes, and stop arrivals from OpenBus into MongoDB."""
    database = raw_db()
    lines = analysed_lines(day, database)
    if not lines:
        raise SystemExit(
            f"No GPS pings with line_ref for {day}: run load-pings first, or the stream "
            "was not running that day."
        )

    def save(collection: str, rows: list[dict]) -> None:
        log.info("Fetched %d rows for %s on %s", len(rows), collection, day)
        docs = raw_zone.to_raw_docs(rows, "id", day, f"stride/{collection}")
        raw_zone.replace_day(database[collection], day, docs)

    with http_session() as session:
        planned = openbus.fetch_planned_rides(session, day, lines)
        plan_ids = {ride["id"] for ride in planned if ride.get("id") is not None}
        if config.BATCH_STOP_MAX_LINES <= 0:
            # Preserved stop facts reference the previous plan. Reject a change of
            # scope before touching raw inputs or lake partitions.
            parents = database["gtfs_ride_stops"].distinct(
                "gtfs_ride_id", {"service_date": day.isoformat()}
            )
            if not plan_ids.issuperset(parents):
                raise RuntimeError(
                    f"Plan for {day} drops rides with preserved stops. "
                    "Rerun with stop extraction enabled."
                )
        save("gtfs_rides", planned)
        actual = siri_rides_of_plan(openbus.fetch_actual_rides(session, day, lines), plan_ids)
        save("siri_rides", actual)
        save("gtfs_routes", openbus.fetch_routes(session, day, lines))

        # Stop rerun policy (kept in sync with spark_jobs/batch_etl.py):
        #   - BATCH_STOP_MAX_LINES <= 0: stops disabled -> preserve existing Mongo stop docs.
        #   - BATCH_STOP_MAX_LINES > 0:  stops enabled  -> replace_day clears or replaces stops.
        if config.BATCH_STOP_MAX_LINES <= 0:
            log.info(
                "Stop extraction disabled (BATCH_STOP_MAX_LINES=%d); preserving existing "
                "stop docs in MongoDB for %s",
                config.BATCH_STOP_MAX_LINES,
                day,
            )
            return
        stop_lines = set(lines[: config.BATCH_STOP_MAX_LINES])
        gtfs_ids, siri_ids = _collect_stop_ride_ids(planned, actual, stop_lines)
        log.info(
            "Extracting stops for %d lines (%d GTFS rides, %d SIRI rides)",
            len(stop_lines),
            len(gtfs_ids),
            len(siri_ids),
        )
        save("gtfs_ride_stops", openbus.fetch_planned_ride_stops(session, day, gtfs_ids))
        save("siri_ride_stops", openbus.fetch_actual_ride_stops(session, day, siri_ids))


def check(day: date) -> None:
    """Run all warehouse data-quality checks for `day` and exit non-zero if any fail."""
    with closing(
        psycopg2.connect(
            host=config.DWH_HOST,
            port=config.DWH_PORT,
            dbname=config.DWH_DB,
            user=config.DWH_USER,
            password=config.DWH_PASSWORD,
        )
    ) as conn:
        results = quality.run_checks(conn, day)

    failed_checks = [name for name, violations in results if violations]
    if failed_checks:
        raise SystemExit(f"{len(failed_checks)} data quality check(s) failed: {failed_checks}")


def print_top_lines(day: date) -> None:
    """Prints a BATCH_LINE_REFS value: the busiest lines of the 7 days ending on `day`."""
    lines = raw_zone.top_lines_in_window(raw_db()["vehicle_pings"], day, 7, config.BATCH_MAX_LINES)
    print(f"BATCH_LINE_REFS={','.join(map(str, lines))}")


STEP_HANDLERS = {
    "load-pings": load_pings,
    "extract": extract,
    "check": check,
    "top-lines": print_top_lines,
}


def main() -> None:
    """Parse CLI arguments and run the requested batch step."""
    logging.basicConfig(
        level=config.LOG_LEVEL,
        format="%(asctime)s %(levelname)-7s %(name)s | %(message)s",
    )
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=list(STEP_HANDLERS))
    parser.add_argument("--date", type=date.fromisoformat, default=None)
    args = parser.parse_args()

    day = args.date or (datetime.now(openbus.ISRAEL_TZ).date() - timedelta(days=1))
    STEP_HANDLERS[args.step](day)


if __name__ == "__main__":
    main()
