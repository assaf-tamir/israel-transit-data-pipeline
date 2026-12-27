import logging
from unittest.mock import Mock

import pytest

from common.infra import DeliveryReport
from transit.bus_producer import build_bus_event, classify_speed, publish_events

PING = {
    "id": 9001,
    "recorded_at_time": "2026-12-16T10:00:00+00:00",
    "lat": 32.08,
    "lon": 34.78,
    "velocity": 42,
    "siri_route__operator_ref": 14,
    "siri_route__line_ref": 777,
    "siri_ride__vehicle_ref": "1234567",
}


@pytest.mark.parametrize(
    ("velocity", "expected"),
    [
        (None, "UNKNOWN"),
        (0, "STOPPED"),
        (0.0, "STOPPED"),
        (-3, "STOPPED"),
        (1, "CONGESTED"),
        (14.9, "CONGESTED"),
        (15, "FLOWING"),
        (90, "FLOWING"),
    ],
)
def test_classify_speed_thresholds(velocity, expected):
    assert classify_speed(velocity) == expected


def test_event_is_enriched_from_route_lookup():
    event = build_bus_event(PING, {777: {"line_number": "96", "route_name": "TLV-JLM"}})
    assert event == {
        "event_id": "9001",
        "timestamp": "2026-12-16T10:00:00+00:00",
        "operator_id": 14,
        "line_ref": 777,
        "operator_name": "נתיב אקספרס",
        "line_number": "96",
        "route_name": "TLV-JLM",
        "vehicle_id": "1234567",
        "velocity_kmh": 42,
        "traffic_status": "FLOWING",
        "location": {"lat": 32.08, "lon": 34.78},
    }


def test_unknown_line_and_operator_fall_back():
    ping = {**PING, "siri_route__operator_ref": 99, "velocity": None}
    event = build_bus_event(ping, {})
    assert event is not None
    assert event["line_number"] == "777"
    assert event["route_name"] == "N/A"
    assert event["operator_name"] == "Operator 99"
    assert event["velocity_kmh"] is None
    assert event["traffic_status"] == "UNKNOWN"


def test_missing_speed_is_distinguished_from_real_zero():
    unknown_event = build_bus_event({**PING, "velocity": None}, {})
    zero_int_event = build_bus_event({**PING, "velocity": 0}, {})
    zero_float_event = build_bus_event({**PING, "velocity": 0.0}, {})

    assert unknown_event is not None
    assert unknown_event["velocity_kmh"] is None
    assert unknown_event["traffic_status"] == "UNKNOWN"

    for event in (zero_int_event, zero_float_event):
        assert event is not None
        assert event["velocity_kmh"] == 0.0
        assert isinstance(event["velocity_kmh"], float)
        assert event["traffic_status"] == "STOPPED"


@pytest.mark.parametrize(
    "overrides",
    [
        {"id": None},
        {"id": ""},
        {"id": "   "},
        {"recorded_at_time": None},
        {"recorded_at_time": ""},
        {"recorded_at_time": "   "},
        {"recorded_at_time": "not-a-timestamp"},
        {"recorded_at_time": "2026-12-16"},
        {"recorded_at_time": "2026-12-16T10:00:00"},
        {"recorded_at_time": 12345},
    ],
)
def test_invalid_event_id_or_timestamp_is_skipped_with_warning(overrides, caplog):
    with caplog.at_level(logging.WARNING, logger="bus_producer"):
        assert build_bus_event({**PING, **overrides}, {}) is None
    assert any("invalid event_id" in rec.message for rec in caplog.records)


@pytest.mark.parametrize("velocity", ["invalid", -1, float("nan"), float("inf")])
def test_invalid_speed_does_not_break_a_batch(velocity):
    event = build_bus_event({**PING, "velocity": velocity}, {})
    assert event["velocity_kmh"] is None
    assert event["traffic_status"] == "UNKNOWN"


def test_utc_z_suffix_timestamp_is_accepted():
    event = build_bus_event({**PING, "recorded_at_time": "2026-12-16T10:00:00Z"}, {})
    assert event is not None
    assert event["timestamp"] == "2026-12-16T10:00:00Z"


def test_publish_events_skips_invalid_pings_and_raises_on_pending_flush():
    producer = Mock()
    producer.flush.return_value = 1
    report = DeliveryReport(logging.getLogger("test"))

    with pytest.raises(RuntimeError, match="1 still pending"):
        publish_events(producer, [{**PING, "id": None}, PING], {}, report)

    producer.produce.assert_called_once()
    producer.flush.assert_called_once_with(30)


def test_publish_events_raises_on_delivery_failure_even_when_flush_returns_zero():
    class FailingProducer:
        def produce(self, topic, key, value, on_delivery):
            msg = Mock()
            msg.key.return_value = key
            on_delivery("broker timeout", msg)

        def poll(self, timeout):
            return 0

        def flush(self, timeout):
            return 0

    report = DeliveryReport(logging.getLogger("test"))
    with pytest.raises(RuntimeError, match="1 failed, 0 still pending"):
        publish_events(FailingProducer(), [PING], {}, report)


def test_publish_events_returns_skipped_count_when_all_acknowledged():
    class AckProducer:
        def __init__(self):
            self.produced = 0

        def produce(self, topic, key, value, on_delivery):
            self.produced += 1
            on_delivery(None, Mock())

        def poll(self, timeout):
            return 0

        def flush(self, timeout):
            return 0

    producer = AckProducer()
    report = DeliveryReport(logging.getLogger("test"))
    skipped = publish_events(
        producer,
        [{**PING, "id": None}, {**PING, "recorded_at_time": "bad"}, PING],
        {},
        report,
    )
    assert skipped == 2
    assert producer.produced == 1
    assert report.delivered == 1
    assert report.failed == 0


def test_vehicle_id_falls_back_to_record_id():
    event = build_bus_event({**PING, "siri_ride__vehicle_ref": None}, {})
    assert event is not None
    assert event["vehicle_id"] == "9001"


@pytest.mark.parametrize("missing", ["lat", "lon"])
def test_ping_without_coordinates_is_skipped(missing):
    assert build_bus_event({**PING, missing: None}, {}) is None


def test_gtfs_agency_name_wins_over_local_dictionary():
    route = {"line_number": "96", "route_name": "x", "agency_name": "Official Agency"}
    event = build_bus_event(PING, {777: route})
    assert event is not None
    assert event["operator_name"] == "Official Agency"


def test_route_cache_keeps_newest_row_per_line(monkeypatch):
    from transit import bus_producer

    monkeypatch.setattr(bus_producer, "_ROUTE_CACHE", {})
    bus_producer.cache_latest_routes(
        [
            {"line_ref": 1, "route_short_name": "1", "route_long_name": "new", "agency_name": "A"},
            {"line_ref": 1, "route_short_name": "1", "route_long_name": "old", "agency_name": "A"},
            {"line_ref": 2, "route_short_name": None, "route_long_name": None},
            {"line_ref": None},
        ]
    )
    assert bus_producer._ROUTE_CACHE == {
        1: {"line_number": "1", "route_name": "new", "agency_name": "A"},
        2: {"line_number": "2", "route_name": "N/A", "agency_name": None},
    }
