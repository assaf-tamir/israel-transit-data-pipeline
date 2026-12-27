"""Streaming sink: Kafka -> Bronze landing zone (raw unmodified NDJSON files on disk).

How this consumer works step by step:
  1. Subscribe in its own consumer group (`transit-landing-sink`), completely independent of the
     Elasticsearch sink — if Elasticsearch goes down, raw history is still safely archived.
  2. Buffer raw message bytes without parsing or modifying them (even malformed JSON is preserved).
  3. Flush every `BATCH_MAX_MESSAGES` or `BATCH_MAX_SECONDS` into UTC processing-time folders:
         data/landing/topic=<topic>/dt=YYYY-MM-DD/hour=HH/part-p<partition>-o<first>-o<last>.ndjson
  4. Write each file atomically (`*.tmp` + `fsync` + `os.replace`) and only then commit Kafka
     offsets (at-least-once delivery).

Delivery & replay contract (at-least-once):
  Landing paths include both the processing UTC date/hour and the batch's Kafka partition and
  offset range. Replaying the exact same batch within the same UTC hour overwrites the same file,
  but replaying across a UTC hour boundary or with different batch sizes writes a distinct file
  containing overlapping offsets. Landing files are therefore at-least-once raw archives;
  downstream consumers and batch ETL jobs must deduplicate records by `event_id`.
"""

from __future__ import annotations

import logging
import os
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from common import config
from common.infra import make_consumer, poll_batches, setup_logging

log = logging.getLogger("landing_consumer")

LANDING_DIR = Path(config.LANDING_DIR)
BATCH_MAX_MESSAGES = int(os.getenv("LANDING_BATCH_MAX_MESSAGES", "500"))
BATCH_MAX_SECONDS = float(os.getenv("LANDING_BATCH_MAX_SECONDS", "30"))


def landing_path(
    base: Path,
    topic: str,
    written_at: datetime,
    partition: int,
    first_offset: int,
    last_offset: int,
) -> Path:
    """Build a deterministic path from UTC processing time and the batch's Kafka offset range."""
    utc_time = written_at.astimezone(timezone.utc)
    filename = f"part-p{partition}-o{first_offset:012d}-o{last_offset:012d}.ndjson"
    return base / f"topic={topic}" / f"dt={utc_time:%Y-%m-%d}" / f"hour={utc_time:%H}" / filename


def _atomic_write(path: Path, lines: list[bytes]) -> None:
    """Write via `*.tmp` + `fsync` + `os.replace` so readers never see a partial file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp_path = path.with_name(path.name + ".tmp")
    try:
        with open(temp_path, "wb") as temp_file:
            for line in lines:
                temp_file.write(line.rstrip(b"\n") + b"\n")
            temp_file.flush()
            os.fsync(temp_file.fileno())
        os.replace(temp_path, path)
    finally:
        temp_path.unlink(missing_ok=True)


def write_batch(base: Path, written_at: datetime, batch: dict) -> list[Path]:
    """Write one NDJSON file per (topic, partition), sorted by offset, keeping raw bytes as-is."""
    written_files: list[Path] = []
    for topic, records in batch.items():
        by_partition: dict[int, list] = {}
        for partition, offset, value in records:
            by_partition.setdefault(partition, []).append((offset, value))

        for partition, items in by_partition.items():
            items.sort()
            output_path = landing_path(
                base, topic, written_at, partition, items[0][0], items[-1][0]
            )
            _atomic_write(output_path, [value for _, value in items])
            written_files.append(output_path)

    return written_files


def run_consumer() -> None:
    """Archive raw messages and commit Kafka offsets only after the files are on disk."""
    setup_logging()
    topic = config.TRANSIT_TOPIC
    log.info("Landing %s into %s (Ctrl+C to stop)", topic, LANDING_DIR.resolve())
    with closing(make_consumer(config.LANDING_GROUP)) as consumer:
        for records, received in poll_batches(
            consumer,
            lambda msg: (msg.partition() or 0, msg.offset() or 0, msg.value() or b""),
            max_size=BATCH_MAX_MESSAGES,
            max_seconds=BATCH_MAX_SECONDS,
            poll_timeout=1.0,
        ):
            files = write_batch(LANDING_DIR, datetime.now(timezone.utc), {topic: records})
            consumer.commit(asynchronous=False)
            log.info("Landed %d msgs in %d file(s), offsets committed", received, len(files))


if __name__ == "__main__":
    run_consumer()
