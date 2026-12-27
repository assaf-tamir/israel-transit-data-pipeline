"""Logging, Kafka clients and graceful shutdown for the streaming services."""

from __future__ import annotations

import logging
import signal
import threading
import time

from confluent_kafka import Consumer, KafkaError, Producer

from common import config

log = logging.getLogger(__name__)


def setup_logging() -> None:
    """Configure console logging and attach Elasticsearch shipping when `LOG_TO_ES=true`."""
    logging.basicConfig(
        level=config.LOG_LEVEL,
        format="%(asctime)s %(levelname)-7s %(name)s | %(message)s",
    )
    if config.LOG_TO_ES:
        # Imported lazily so containers that do not ship logs do not start a background thread.
        from common.es_logging import ElasticsearchLogHandler

        handler = ElasticsearchLogHandler(config.ES_URL, config.LOG_INDEX, config.SERVICE_NAME)
        logging.getLogger().addHandler(handler)


class DeliveryReport:
    """Kafka delivery callback that tracks how many messages were accepted or rejected."""

    def __init__(self, logger: logging.Logger) -> None:
        self.delivered = 0
        self.failed = 0
        self._log = logger

    def __call__(self, error, message) -> None:
        if error is not None:
            self.failed += 1
            self._log.error("Delivery failed for key=%s: %s", message.key(), error)
        else:
            self.delivered += 1


def make_producer() -> Producer:
    """Create a Kafka producer configured for reliable, duplicate-free writes."""
    # Idempotence + acks="all" ensures broker retries neither duplicate nor lose acknowledged data.
    return Producer(
        {
            "bootstrap.servers": config.KAFKA_BOOTSTRAP,
            "enable.idempotence": True,
            "acks": "all",
            "linger.ms": 50,
        }
    )


def make_consumer(group: str) -> Consumer:
    """Each sink commits offsets independently after its writes succeed."""
    consumer = Consumer(
        {
            "bootstrap.servers": config.KAFKA_BOOTSTRAP,
            "group.id": group,
            "auto.offset.reset": "earliest",
            "enable.auto.commit": False,
        }
    )
    consumer.subscribe([config.TRANSIT_TOPIC])
    return consumer


def _poll_message(consumer: Consumer, timeout: float):
    """Treat poll errors like idle polls so buffered records can still time out."""
    message = consumer.poll(timeout=timeout)
    if message is None:
        return None
    error = message.error()
    if error is None:
        return message

    # The topic may not exist until the producer first runs.
    if error.code() == KafkaError.UNKNOWN_TOPIC_OR_PART:
        log.warning("Kafka: %s", error.str())
    else:
        log.error("Kafka: %s", error.str())
    return None


def poll_batches(
    consumer: Consumer,
    parse,
    *,
    max_size: int,
    max_seconds: float,
    poll_timeout: float,
):
    """Yield `(batch, received)` tuples; the caller writes and commits before polling resumes."""
    stop = shutdown_event()
    batch = []
    received = 0
    started = time.monotonic()
    while not stop.is_set():
        message = _poll_message(consumer, poll_timeout)
        if message is not None:
            received += 1
            record = parse(message)
            if record is not None:
                batch.append(record)

        if len(batch) >= max_size or time.monotonic() - started >= max_seconds:
            if received:
                yield batch, received
                batch = []
                received = 0
            started = time.monotonic()

    if received:
        yield batch, received


def shutdown_event() -> threading.Event:
    """Request a graceful stop on Ctrl+C or SIGTERM."""
    stop = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    return stop


def run_job(job, interval_sec: float, logger: logging.Logger) -> int:
    """Run `job` once (`interval_sec <= 0`) or repeatedly every `interval_sec` until stopped.

    `job` returns the number of failed deliveries. In one-shot mode that decides the process exit
    code; in loop mode exceptions are logged and retried on the next tick so the container stays up.
    """
    if interval_sec <= 0:
        return 1 if job() else 0

    stop = shutdown_event()
    logger.info("Loop mode: running every %ss (Ctrl+C to stop)", interval_sec)
    while not stop.is_set():
        started = time.monotonic()
        try:
            job()
        except Exception:
            logger.exception("Run failed; will retry on the next tick")

        stop.wait(max(0.0, interval_sec - (time.monotonic() - started)))
    return 0
