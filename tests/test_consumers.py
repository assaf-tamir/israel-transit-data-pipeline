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


def test_disk_failure_closes_consumer_without_commit(monkeypatch, consumer):
    consumer.poll.side_effect = consumer.stream(message(b"{}"))
    monkeypatch.setattr(landing_consumer, "setup_logging", lambda: None)
    monkeypatch.setattr(landing_consumer, "write_batch", Mock(side_effect=OSError("full")))
    with pytest.raises(OSError, match="full"):
        landing_consumer.run_consumer()
    consumer.commit.assert_not_called()
    consumer.close.assert_called_once()
