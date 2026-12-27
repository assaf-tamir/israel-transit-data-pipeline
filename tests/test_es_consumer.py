import json

import pytest

import es_consumer
from es_consumer import Doc, build_doc_id, bulk_body, flush, parse_message


class FakeResponse:
    def __init__(self, status_code, body=None):
        self.status_code = status_code
        self._body = body or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._body


class FakeSession:
    """Returns scripted responses and records the docs sent in each bulk request."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.sent = []

    def post(self, url, data, headers, timeout):
        lines = data.decode("utf-8").strip().split("\n")
        self.sent.append([json.loads(line)["index"]["_id"] for line in lines[::2]])
        return self.responses.pop(0)


def items(*statuses):
    out = []
    for status in statuses:
        item = {"status": status}
        if status >= 400:
            item["error"] = {"type": "mapper_parsing_exception" if status == 400 else "es_rejected"}
        out.append({"index": item})
    return FakeResponse(200, {"errors": any(s >= 400 for s in statuses), "items": out})


def doc(doc_id, topic="transit.buses"):
    return Doc(topic, "transit-buses", doc_id, {"vehicle_id": doc_id})


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(es_consumer.time, "sleep", lambda s: None)


def test_transit_doc_id_is_stable_and_url_safe():
    payload = {"vehicle_id": "77", "timestamp": "2026-12-16T10:00:00+02:00"}
    assert build_doc_id(payload) == "77_2026-12-16T10-00-00_02-00"


@pytest.mark.parametrize(
    "payload",
    [
        {"vehicle_id": "77"},
        {"timestamp": "2026-12-16T10:00:00+02:00"},
        {"vehicle_id": "", "timestamp": "2026-12-16T10:00:00+02:00"},
    ],
)
def test_doc_id_requires_key_fields(payload):
    with pytest.raises(ValueError):
        build_doc_id(payload)


@pytest.mark.parametrize(
    ("topic", "value"),
    [("transit.buses", b"{not json"), ("transit.buses", b"[1, 2]"), ("other.topic", b"{}")],
)
def test_parse_message_rejects_bad_input(topic, value):
    with pytest.raises(ValueError):
        parse_message(topic, value)


def test_parse_message_routes_topic_to_index():
    payload = {"vehicle_id": "77", "timestamp": "2026-12-16T10:00:00+02:00"}
    parsed = parse_message("transit.buses", json.dumps(payload).encode())
    assert parsed == Doc("transit.buses", "transit-buses", "77_2026-12-16T10-00-00_02-00", payload)


def test_bulk_body_is_ndjson_with_trailing_newline():
    body = bulk_body([doc("1"), doc("2")]).decode("utf-8")
    assert body.endswith("\n")
    lines = body.strip().split("\n")
    assert [json.loads(line) for line in lines] == [
        {"index": {"_index": "transit-buses", "_id": "1"}}, {"vehicle_id": "1"},
        {"index": {"_index": "transit-buses", "_id": "2"}}, {"vehicle_id": "2"},
    ]  # fmt: skip


def test_flush_sends_permanent_item_errors_to_dlq():
    session = FakeSession([items(201, 400, 200)])
    dead = []

    stored = flush(session, [doc("a"), doc("b"), doc("c")], lambda *args: dead.append(args))

    assert stored["transit.buses"] == 2
    assert [d[0] for d in dead] == ["transit.buses"]
    assert json.loads(dead[0][1]) == {"vehicle_id": "b"}
    assert "mapper_parsing_exception" in dead[0][2]


def test_flush_retries_only_items_rejected_with_429():
    session = FakeSession([items(201, 429, 201), items(201)])

    stored = flush(session, [doc("a"), doc("b"), doc("c")], lambda *args: None)

    assert stored["transit.buses"] == 3
    assert session.sent == [["a", "b", "c"], ["b"]]


@pytest.mark.parametrize("status", [500, 502, 503, 504])
def test_flush_retries_transient_per_item_5xx_while_400_goes_straight_to_dlq(status):
    session = FakeSession([items(201, status, 400), items(201)])
    dead = []

    stored = flush(session, [doc("a"), doc("b"), doc("c")], lambda *args: dead.append(args))

    assert stored["transit.buses"] == 2
    assert session.sent == [["a", "b", "c"], ["b"]]
    assert len(dead) == 1
    assert json.loads(dead[0][1]) == {"vehicle_id": "c"}
    assert "mapper_parsing_exception" in dead[0][2]


def test_flush_raises_after_exhausting_per_item_503_retries_without_dlq():
    session = FakeSession([items(503)] * es_consumer.BULK_ATTEMPTS)
    dead = []

    with pytest.raises(RuntimeError, match="still rejected"):
        flush(session, [doc("a")], lambda *args: dead.append(args))

    assert len(session.sent) == es_consumer.BULK_ATTEMPTS
    assert dead == []


def test_flush_retries_whole_request_on_5xx():
    session = FakeSession([FakeResponse(503), items(201)])
    assert flush(session, [doc("a")], lambda *args: None)["transit.buses"] == 1


def test_flush_raises_when_es_stays_down_so_offsets_are_not_committed():
    session = FakeSession([FakeResponse(503)] * es_consumer.BULK_ATTEMPTS)
    with pytest.raises(RuntimeError):
        flush(session, [doc("a")], lambda *args: None)
