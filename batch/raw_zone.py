"""Bronze (raw) zone helpers for storing unmodified source records in MongoDB.

How the Bronze layer works in this pipeline:
    1. Every incoming record keeps its original fields plus lineage metadata (`_id`,
       `service_date`, `_source`, `_ingested_at`).
    2. Using the source's natural ID as MongoDB's `_id` and writing with `upsert=True`
       makes re-runs idempotent: re-loading a day replaces existing documents instead of
       creating duplicates.
    3. Every document carries `service_date` (indexed in `docker/mongo/init-users.js`),
       so Spark can read just one day's partition quickly.
"""

from __future__ import annotations

import json
import logging
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from pymongo import ReplaceOne
from pymongo.collection import Collection

from batch.openbus import ISRAEL_TZ

log = logging.getLogger("batch.raw_zone")

WRITE_BATCH = 1000


def to_raw_docs(rows: list[dict], id_field: str, day: date, source: str) -> list[dict]:
    """Attach `_id`, `service_date`, and lineage fields; skip rows missing an ID."""
    ingested_at = datetime.now(timezone.utc).isoformat()
    docs: list[dict] = []
    for row in rows:
        if row.get(id_field) is None:
            continue
        docs.append(
            {
                **row,
                "_id": row[id_field],
                "service_date": day.isoformat(),
                "_source": source,
                "_ingested_at": ingested_at,
            }
        )
    return docs


def upsert_many(collection: Collection, docs: list[dict], *, chunk_size: int = WRITE_BATCH) -> int:
    """Write documents in chunks using idempotent upserts keyed by `_id`."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive")
    for start in range(0, len(docs), chunk_size):
        batch = docs[start : start + chunk_size]
        operations = [ReplaceOne({"_id": doc["_id"]}, doc, upsert=True) for doc in batch]
        # ordered=False lets MongoDB apply independent upserts in parallel within the batch.
        collection.bulk_write(operations, ordered=False)
    log.info("%s: upserted %d docs", collection.name, len(docs))
    return len(docs)


def replace_day(
    collection: Collection,
    day: date,
    docs: list[dict],
    *,
    chunk_size: int = WRITE_BATCH,
) -> int:
    """Publish a complete day using MongoDB's atomic $out on a standalone server.

    The single batch writer stages one date, then MongoDB builds a replacement with
    the other dates and the existing indexes. An interrupted copy leaves the live
    collection untouched. This trades temporary disk space for a safe cutover.
    """
    day_filter = {"service_date": day.isoformat()}
    staging = collection.database[f"{collection.name}__staging"]
    staging.delete_many(day_filter)
    upsert_many(staging, docs, chunk_size=chunk_size)
    staged_count = staging.count_documents(day_filter)
    if staged_count != len(docs):
        raise RuntimeError(
            f"{collection.name}: staged {staged_count} docs for {day}, "
            f"expected {len(docs)}; aborting live replacement"
        )

    collection.aggregate(
        [
            {"$match": {"service_date": {"$ne": day.isoformat()}}},
            {"$unionWith": {"coll": staging.name, "pipeline": [{"$match": day_filter}]}},
            {"$out": collection.name},
        ]
    )
    staging.delete_many(day_filter)
    return staged_count


# ---------------------------------------------------------------- landing -> raw pings


def landing_files(landing_dir: Path, topic: str, day: date) -> list[Path]:
    """Return NDJSON landing files that may contain events for Israel service date `day`.

    Landing folders are partitioned by UTC *processing* date, while a service day is an
    Israel-local *event* date, so we scan the day before, the day itself, and the day after.
    """
    files: list[Path] = []
    for offset in (-1, 0, 1):
        folder = landing_dir / f"topic={topic}" / f"dt={day + timedelta(days=offset)}"
        files.extend(sorted(folder.glob("hour=*/*.ndjson")))
    return files


def ping_doc(event: dict, day: date) -> dict | None:
    """Convert one landing bus event into a Mongo raw ping doc, or None if not on `day`."""
    timestamp_str = event.get("timestamp")
    event_id = event.get("event_id")
    if not timestamp_str or not event_id:
        return None
    try:
        local_day = (
            datetime.fromisoformat(timestamp_str.replace("Z", "+00:00"))
            .astimezone(ISRAEL_TZ)
            .date()
        )
    except ValueError:
        return None
    if local_day != day:
        return None

    # Flatten nested `location: {lat, lon}` into top-level fields so Spark can read them cleanly.
    doc = dict(event)
    location = doc.pop("location", None) or {}
    return {
        **doc,
        "_id": event_id,
        "lat": location.get("lat"),
        "lon": location.get("lon"),
        "service_date": day.isoformat(),
        "_source": "landing",
    }


def read_pings(files: list[Path], day: date, stats: Counter[str]):
    """Stream valid ping documents for `day` from NDJSON files, counting skipped records."""
    for path in files:
        with open(path, encoding="utf-8") as ndjson_file:
            for line in ndjson_file:
                try:
                    event = json.loads(line)
                except json.JSONDecodeError:
                    stats["bad_json"] += 1  # Already routed to pipeline.dlq; keep going.
                    continue
                doc = ping_doc(event, day) if isinstance(event, dict) else None
                if doc is None:
                    stats["other_day_or_invalid"] += 1
                    continue
                stats["kept"] += 1
                yield doc


def top_lines(collection: Collection, day: date, max_lines: int) -> list[int]:
    """Return the `max_lines` busiest bus lines (by GPS ping count) for `day`.

    If the live stream was not running on `day`, fall back to the most recent day that has
    pings so historical backfills still analyse the same active lines.
    """
    source_day = day.isoformat()
    if not collection.find_one({"service_date": source_day, "line_ref": {"$ne": None}}):
        latest = collection.find_one(
            {"line_ref": {"$ne": None}},
            sort=[("service_date", -1)],
            projection=["service_date"],
        )
        if latest is None:
            return []
        source_day = latest["service_date"]
        log.warning("No pings with line_ref on %s; using the busiest lines of %s", day, source_day)
    return _busiest(collection, [source_day], max_lines)


def top_lines_in_window(
    collection: Collection, last_day: date, days: int, max_lines: int
) -> list[int]:
    """The busiest lines over `days` days ending on `last_day`: a stable set for
    BATCH_LINE_REFS, so every day of a backfill covers the same lines."""
    service_dates = [(last_day - timedelta(days=i)).isoformat() for i in range(days)]
    return _busiest(collection, service_dates, max_lines)


def _busiest(collection: Collection, service_dates: list[str], max_lines: int) -> list[int]:
    pipeline = [
        {"$match": {"service_date": {"$in": service_dates}, "line_ref": {"$ne": None}}},
        {"$group": {"_id": "$line_ref", "pings": {"$sum": 1}}},
        {"$sort": {"pings": -1, "_id": 1}},
        {"$limit": max_lines},
    ]
    return [int(row["_id"]) for row in collection.aggregate(pipeline)]
