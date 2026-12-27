"""Streaming sink: Kafka (`transit.buses`) -> Elasticsearch via the Bulk API.

How this consumer works step by step:
  1. Poll messages from Kafka with auto-commit turned off.
  2. Parse each JSON message and build a deterministic document `_id` (`{vehicle_id}_{timestamp}`).
  3. Send bad records (corrupt JSON, missing fields, ES mapping errors) to the Dead-Letter Queue
     (`pipeline.dlq`) so one broken message never stalls the pipeline or vanishes silently.
  4. Flush batches to Elasticsearch `/_bulk`, retrying transient 429/5xx/network errors with
     exponential backoff.
  5. Manually commit Kafka offsets ONLY after Elasticsearch and the DLQ accept the batch
     (at-least-once delivery; deterministic `_id`s make replays idempotent overwrites).
"""

from __future__ import annotations

import json
import logging
import time
from collections import Counter
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timezone

import requests

from common import config
from common.infra import make_consumer, make_producer, poll_batches, setup_logging

log = logging.getLogger("es_consumer")

BULK_ATTEMPTS = 5
TRANSIENT_ITEM_STATUSES = {429, 500, 502, 503, 504}
RETRYABLE_STATUS = TRANSIENT_ITEM_STATUSES


@dataclass
class Doc:
    """One parsed Kafka message ready to be indexed into Elasticsearch."""

    topic: str
    index: str
    doc_id: str
    payload: dict


def build_doc_id(payload: dict) -> str:
    """Build a deterministic, URL-safe `_id` from vehicle_id + timestamp so replays overwrite."""
    vehicle_id, timestamp = payload.get("vehicle_id"), payload.get("timestamp")
    if not vehicle_id or not timestamp:
        raise ValueError("transit event without vehicle_id/timestamp")
    return f"{vehicle_id}_{timestamp}".replace(":", "-").replace("+", "_")


def parse_message(topic: str, value: bytes) -> Doc:
    """Decode and validate one Kafka message; raises ValueError for DLQ records."""
    if topic != config.TRANSIT_TOPIC:
        raise ValueError(f"unexpected topic {topic!r}")
    try:
        payload = json.loads(value.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError(f"invalid JSON: {error}") from error
    if not isinstance(payload, dict):
        raise ValueError("payload is not a JSON object")
    return Doc(topic, config.TRANSIT_INDEX, build_doc_id(payload), payload)


def bulk_body(docs: list[Doc]) -> bytes:
    """Serialize docs into Elasticsearch Bulk API NDJSON (action line + payload line)."""
    lines = [
        line
        for doc in docs
        for line in (
            json.dumps({"index": {"_index": doc.index, "_id": doc.doc_id}}),
            json.dumps(doc.payload, ensure_ascii=False),
        )
    ]
    return ("\n".join(lines) + "\n").encode("utf-8")


def _post_bulk(session: requests.Session, docs: list[Doc]) -> dict:
    """POST one Bulk batch to Elasticsearch, retrying connection errors and 429/5xx."""
    body = bulk_body(docs)
    for attempt in range(1, BULK_ATTEMPTS + 1):
        try:
            response = session.post(
                f"{config.ES_URL}/_bulk",
                data=body,
                headers={"Content-Type": "application/x-ndjson"},
                timeout=30,
            )
            if response.status_code not in RETRYABLE_STATUS:
                response.raise_for_status()
                return response.json()
            reason = f"HTTP {response.status_code}"
        except (requests.ConnectionError, requests.Timeout) as error:
            reason = str(error)

        if attempt < BULK_ATTEMPTS:
            # Exponential backoff (1s, 2s, 4s, 8s) gives Elasticsearch room to recover.
            delay = 2 ** (attempt - 1)
            log.warning(
                "Bulk %d/%d failed (%s), retry in %ss", attempt, BULK_ATTEMPTS, reason, delay
            )
            time.sleep(delay)

    raise RuntimeError(f"Elasticsearch bulk failed after {BULK_ATTEMPTS} attempts")


def flush(session: requests.Session, docs: list[Doc], dead_letter) -> Counter:
    """Index `docs` into Elasticsearch and return counts stored per Kafka topic.

    Per-item transient errors (429/5xx) are retried with backoff; permanent errors (e.g. 400
    mapping conflicts) go straight to DLQ; persistent ES outages raise RuntimeError so Kafka
    offsets are not committed.
    """
    pending = docs
    stored: Counter = Counter()

    for attempt in range(1, BULK_ATTEMPTS + 1):
        result = _post_bulk(session, pending)
        retry_docs: list[Doc] = []

        for doc, item in zip(pending, result.get("items", []), strict=True):
            outcome = item.get("index", {})
            error = outcome.get("error")
            if error is None:
                stored[doc.topic] += 1
            elif outcome.get("status") in TRANSIENT_ITEM_STATUSES:
                retry_docs.append(doc)
            else:
                dead_letter(doc.topic, json.dumps(doc.payload).encode("utf-8"), json.dumps(error))

        if not retry_docs:
            return stored

        pending = retry_docs
        if attempt < BULK_ATTEMPTS:
            delay = 2 ** (attempt - 1)
            log.warning(
                "%d docs rejected with transient status, retry %d/%d in %ss",
                len(retry_docs),
                attempt,
                BULK_ATTEMPTS,
                delay,
            )
            time.sleep(delay)

    raise RuntimeError(f"{len(pending)} docs still rejected after {BULK_ATTEMPTS} attempts")


class DeadLetterWriter:
    """Publishes unindexable messages (with error metadata) to the Dead-Letter Queue topic."""

    def __init__(self) -> None:
        self._producer = make_producer()
        self.count = 0
        self._errors: list[str] = []

    def _on_delivery(self, error, _message) -> None:
        if error is not None:
            self._errors.append(str(error))
            log.error("DLQ delivery failed: %s", error)

    def __call__(self, topic: str, value: bytes, reason: str) -> None:
        self.count += 1
        log.warning("DLQ <- %s: %s", topic, reason[:200])
        envelope = {
            "source_topic": topic,
            "error": reason,
            "failed_at": datetime.now(timezone.utc).isoformat(),
            "raw_value": value.decode("utf-8", errors="replace"),
        }
        payload = json.dumps(envelope, ensure_ascii=False).encode("utf-8")
        self._producer.produce(config.DLQ_TOPIC, value=payload, on_delivery=self._on_delivery)

    def flush(self) -> None:
        pending = self._producer.flush(10)
        errors = self._errors
        self._errors = []
        if pending > 0 or errors:
            details = "; ".join(errors[:3])
            suffix = f" ({details})" if details else ""
            raise RuntimeError(
                f"DLQ flush incomplete: {pending} pending, {len(errors)} failed{suffix}"
            )


def run_consumer() -> None:
    """Index valid records and flush the DLQ before committing each Kafka batch."""
    setup_logging()
    dlq_writer = DeadLetterWriter()
    counts: Counter = Counter()

    def parse(message) -> Doc | None:
        topic = message.topic() or ""
        value = message.value() or b""
        try:
            return parse_message(topic, value)
        except ValueError as error:
            dlq_writer(topic, value, str(error))
            return None

    log.info("Listening to %s (Ctrl+C to stop)", config.TRANSIT_TOPIC)
    with closing(make_consumer(config.CONSUMER_GROUP)) as consumer, requests.Session() as session:
        for docs, received in poll_batches(
            consumer,
            parse,
            max_size=config.BATCH_SIZE,
            max_seconds=config.FLUSH_INTERVAL_SEC,
            poll_timeout=0.5,
        ):
            stored = flush(session, docs, dlq_writer) if docs else Counter()
            dlq_writer.flush()
            consumer.commit(asynchronous=False)
            counts.update(stored)
            log.info(
                "Committed %d msgs (%d indexed) | totals %s | DLQ %d",
                received,
                stored.total(),
                dict(counts),
                dlq_writer.count,
            )

    log.info("Stopped. Totals %s | DLQ %d", dict(counts), dlq_writer.count)


if __name__ == "__main__":
    run_consumer()
