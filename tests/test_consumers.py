from threading import Event
from unittest.mock import Mock, call

import pytest

import es_consumer
import landing_consumer
from common import config, infra


def message(value):
    msg = Mock()
    msg.error.return_value = None
    msg.topic.return_value = config.TRANSIT_TOPIC
    msg.value.return_value = value
    msg.partition.return_value = 0
    msg.offset.return_value = 1
    return msg


@pytest.fixture
def consumer(monkeypatch):
    stop = Event()
    kafka = Mock()
    monkeypatch.setattr(infra, "shutdown_event", lambda: stop)
    monkeypatch.setattr(infra, "Consumer", lambda settings: kafka)

    def stream(*messages):
        yield from messages
        stop.set()
        yield None

    kafka.stream = stream
    return kafka


def test_full_batch_and_partial_batch_on_shutdown(consumer):
    consumer.poll.side_effect = consumer.stream(message(b"a"), message(b"b"), message(b"c"))
    batches = infra.poll_batches(
        consumer, lambda msg: msg.value(), max_size=2, max_seconds=60, poll_timeout=1
    )
    assert list(batches) == [([b"a", b"b"], 2), ([b"c"], 1)]


def test_timeout_during_idle_poll(monkeypatch, consumer):
    consumer.poll.side_effect = consumer.stream(message(b"a"), None, message(b"b"))
    clock = Mock()
    # Five seconds elapse during the idle poll between the two messages.
    clock.monotonic.side_effect = [0, 1, 5, 5, 6, 7]
    monkeypatch.setattr(infra, "time", clock)
    batches = infra.poll_batches(
        consumer, lambda msg: msg.value(), max_size=10, max_seconds=5, poll_timeout=1
    )
    assert list(batches) == [([b"a"], 1), ([b"b"], 1)]


def test_malformed_only_batch_flushes_dlq_before_commit(monkeypatch, consumer):
    consumer.poll.side_effect = consumer.stream(message(b"bad JSON"))
    monkeypatch.setattr(es_consumer, "DeadLetterWriter", lambda: consumer.dlq)
    monkeypatch.setattr(es_consumer, "setup_logging", lambda: None)
    es_consumer.run_consumer()

    consumer.dlq.assert_called_once()
    assert consumer.mock_calls[-3:] == [
        call.dlq.flush(),
        call.commit(asynchronous=False),
        call.close(),
    ]


class FakeDlqProducer:
    """Fake Kafka producer that exercises DeadLetterWriter delivery callbacks and flush counts."""

    def __init__(self, *, pending: int = 0, error: str | None = None):
        self._pending = pending
        self._error = error
        self._callbacks = []
        self.produced = []

    def produce(self, topic, value, on_delivery=None):
        self.produced.append((topic, value))
        if on_delivery is not None:
            self._callbacks.append(on_delivery)

    def flush(self, timeout):
        callbacks, self._callbacks = self._callbacks, []
        for callback in callbacks:
            callback(self._error, None)
        return self._pending


def test_dlq_pending_flush_prevents_commit(monkeypatch, consumer):
    consumer.poll.side_effect = consumer.stream(message(b"bad JSON"))
    fake_producer = FakeDlqProducer(pending=1)
    monkeypatch.setattr(es_consumer, "make_producer", lambda: fake_producer)
    monkeypatch.setattr(es_consumer, "setup_logging", lambda: None)

    with pytest.raises(RuntimeError, match="1 pending"):
        es_consumer.run_consumer()

    assert len(fake_producer.produced) == 1
    consumer.commit.assert_not_called()
    consumer.close.assert_called_once()


def test_dlq_async_delivery_failure_prevents_commit_even_when_flush_returns_zero(
    monkeypatch, consumer
):
    consumer.poll.side_effect = consumer.stream(message(b"bad JSON"))
    fake_producer = FakeDlqProducer(pending=0, error="broker unavailable")
    monkeypatch.setattr(es_consumer, "make_producer", lambda: fake_producer)
    monkeypatch.setattr(es_consumer, "setup_logging", lambda: None)

    with pytest.raises(RuntimeError, match=r"1 failed.*broker unavailable"):
        es_consumer.run_consumer()

    assert len(fake_producer.produced) == 1
    consumer.commit.assert_not_called()
    consumer.close.assert_called_once()


def test_dlq_successful_retry_commits_offsets(monkeypatch, consumer):
    consumer.poll.side_effect = consumer.stream(message(b"bad JSON"))
    fake_producer = FakeDlqProducer(pending=0, error=None)
    monkeypatch.setattr(es_consumer, "make_producer", lambda: fake_producer)
    monkeypatch.setattr(es_consumer, "setup_logging", lambda: None)

    es_consumer.run_consumer()

    assert len(fake_producer.produced) == 1
    consumer.commit.assert_called_once_with(asynchronous=False)
    consumer.close.assert_called_once()


def test_disk_failure_closes_consumer_without_commit(monkeypatch, consumer):
    consumer.poll.side_effect = consumer.stream(message(b"{}"))
    monkeypatch.setattr(landing_consumer, "setup_logging", lambda: None)
    monkeypatch.setattr(landing_consumer, "write_batch", Mock(side_effect=OSError("full")))
    with pytest.raises(OSError, match="full"):
        landing_consumer.run_consumer()
    consumer.commit.assert_not_called()
    consumer.close.assert_called_once()
