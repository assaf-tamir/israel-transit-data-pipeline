"""Streaming producer: OpenBus SIRI GPS pings -> enriched JSON events -> Kafka (`transit.buses`).

How each pull works step by step:
  1. Fetch a 15-minute window of recent bus GPS pings from OpenBus, ending 5 minutes ago
     (OpenBus ingests SIRI data with a few minutes of lag).
  2. Batch-lookup GTFS route details (line number, route name, official agency name) for any
     lines not yet in our in-memory cache.
  3. Convert each valid ping into an enriched JSON event with a traffic status label.
  4. Publish each event to Kafka keyed by `vehicle_id` so all events for one bus stay ordered.

Runs once by default; pass `--interval N` to repeat every N seconds.
"""

from __future__ import annotations

import argparse
import json
import logging
import math
import os
from datetime import datetime, timedelta, timezone

import requests
from confluent_kafka import Producer

from common import config
from common.http import http_session
from common.infra import DeliveryReport, make_producer, run_job, setup_logging

log = logging.getLogger("bus_producer")

SIRI_URL = "https://open-bus-stride-api.hasadna.org.il/siri_vehicle_locations/list"
GTFS_ROUTES_URL = "https://open-bus-stride-api.hasadna.org.il/gtfs_routes/list"

OPERATOR_NAMES = {
    3: "אגד",
    4: "אגד תעבורה",
    5: "דן",
    7: "נסיעות ותיירות",
    14: "נתיב אקספרס",
    15: "מטרופולין",
    16: "סופרבוס",
    18: "קווים",
    25: "אלקטרה אפיקים",
    31: "דן בדרום",
    32: "דן באר שבע",
}

CONGESTED_BELOW_KMH = 15
GTFS_BATCH_SIZE = 50
GTFS_LOOKBACK_DAYS = 7

_ROUTE_CACHE: dict[int, dict] = {}


def cache_latest_routes(routes: list[dict]) -> None:
    """Store the first (= newest, since the API sorts by date desc) GTFS row per line_ref."""
    for route in routes:
        line_ref = route.get("line_ref")
        if line_ref is None or line_ref in _ROUTE_CACHE:
            continue
        _ROUTE_CACHE[line_ref] = {
            "line_number": route.get("route_short_name") or str(line_ref),
            "route_name": route.get("route_long_name") or "N/A",
            "agency_name": route.get("agency_name"),
        }


def lookup_route_details(session: requests.Session, line_refs: set[int]) -> dict[int, dict]:
    """Return `line_ref -> {line_number, route_name, agency_name}` from cache + GTFS API."""
    missing_refs = sorted(line_refs - _ROUTE_CACHE.keys())
    log.info("Route details: %d lines, %d new to look up", len(line_refs), len(missing_refs))

    date_from = (datetime.now(timezone.utc) - timedelta(days=GTFS_LOOKBACK_DAYS)).date()
    for start in range(0, len(missing_refs), GTFS_BATCH_SIZE):
        chunk = missing_refs[start : start + GTFS_BATCH_SIZE]
        try:
            response = session.get(
                GTFS_ROUTES_URL,
                params={
                    "line_refs": ",".join(map(str, chunk)),
                    "date_from": date_from.isoformat(),
                    "order_by": "date desc",
                    "limit": len(chunk) * (GTFS_LOOKBACK_DAYS + 2),
                },
                timeout=60,
            )
            response.raise_for_status()
            cache_latest_routes(response.json())
        except (requests.RequestException, ValueError) as error:
            log.warning("GTFS lookup failed for %d lines: %s", len(chunk), error)

    return {ref: _ROUTE_CACHE[ref] for ref in line_refs if ref in _ROUTE_CACHE}


def _valid_timestamp(value: object) -> str | None:
    """Return a trimmed ISO-8601 timestamp string, or None when missing or malformed."""
    if not isinstance(value, str):
        return None
    ts = value.strip()
    if not ts:
        return None
    try:
        stamp = datetime.fromisoformat(ts[:-1] + "+00:00" if ts.endswith(("Z", "z")) else ts)
    except ValueError:
        return None
    if stamp.tzinfo is None:
        return None
    return ts[:-1] + "Z" if ts.endswith("z") else ts


def classify_speed(velocity: float | None) -> str:
    """Turn a vehicle speed (km/h) into a simple traffic status label."""
    if velocity is None:
        return "UNKNOWN"
    if velocity <= 0:
        return "STOPPED"
    if velocity < CONGESTED_BELOW_KMH:
        return "CONGESTED"
    return "FLOWING"


def build_bus_event(bus: dict, route_lookup: dict[int, dict]) -> dict | None:
    """Convert one SIRI ping into a Kafka event dict, or return None if invalid."""
    raw_id = bus.get("id")
    event_id = "" if raw_id is None else str(raw_id).strip()
    timestamp = _valid_timestamp(bus.get("recorded_at_time"))
    if not event_id or timestamp is None:
        log.warning(
            "Skipping SIRI ping with invalid event_id=%r or timestamp=%r",
            raw_id,
            bus.get("recorded_at_time"),
        )
        return None

    lat, lon = bus.get("lat"), bus.get("lon")
    if lat is None or lon is None:
        return None

    operator_id = bus.get("siri_route__operator_ref")
    line_ref = bus.get("siri_route__line_ref")
    route_info = route_lookup.get(line_ref) or {
        "line_number": str(line_ref),
        "route_name": "N/A",
    }
    velocity = bus.get("velocity")
    try:
        velocity_kmh = float(velocity)
        if not math.isfinite(velocity_kmh) or velocity_kmh < 0:
            velocity_kmh = None
    except (TypeError, ValueError):
        velocity_kmh = None
    operator_name = route_info.get("agency_name") or OPERATOR_NAMES.get(
        operator_id, f"Operator {operator_id}"
    )

    return {
        "event_id": event_id,
        "timestamp": timestamp,
        "operator_id": operator_id,
        # Join key to GTFS planned rides and SIRI actual rides in the batch layer.
        "line_ref": line_ref,
        "operator_name": str(operator_name),
        "line_number": route_info["line_number"],
        "route_name": route_info["route_name"],
        "vehicle_id": str(bus.get("siri_ride__vehicle_ref") or event_id),
        "velocity_kmh": velocity_kmh,
        "traffic_status": classify_speed(velocity_kmh),
        "location": {"lat": float(lat), "lon": float(lon)},
    }


def fetch_siri_pings(session: requests.Session, limit: int) -> list[dict]:
    """Download a 15-minute window of SIRI GPS pings ending 5 minutes ago."""
    time_to = datetime.now(timezone.utc) - timedelta(minutes=5)
    time_from = time_to - timedelta(minutes=15)

    response = session.get(
        SIRI_URL,
        params={
            "recorded_at_time_from": time_from.isoformat(),
            "recorded_at_time_to": time_to.isoformat(),
            "limit": limit,
        },
        timeout=30,
    )
    response.raise_for_status()
    raw_buses = response.json()
    log.info("Fetched %d GPS pings from OpenBus", len(raw_buses))
    return raw_buses


def publish_events(
    producer: Producer,
    raw_buses: list[dict],
    route_lookup: dict[int, dict],
    report: DeliveryReport,
) -> int:
    """Build enriched events and send them to Kafka. Returns how many pings were skipped."""
    skipped = 0
    for bus in raw_buses:
        event = build_bus_event(bus, route_lookup)
        if event is None:
            skipped += 1
            continue

        # Keying by vehicle_id keeps every ping from one bus ordered on the same partition.
        producer.produce(
            topic=config.TRANSIT_TOPIC,
            key=event["vehicle_id"].encode("utf-8"),
            value=json.dumps(event, ensure_ascii=False).encode("utf-8"),
            on_delivery=report,
        )
        # Non-blocking poll triggers delivery callbacks so the internal buffer drains.
        producer.poll(0)

    remaining = producer.flush(30)
    if remaining > 0 or report.failed > 0:
        raise RuntimeError(
            f"Kafka delivery incomplete: {report.failed} failed, "
            f"{remaining} still pending after flush"
        )
    return skipped


def run_producer(limit: int = 150) -> int:
    """Run one OpenBus -> Kafka pull. Raises RuntimeError if Kafka fails to acknowledge."""
    with http_session() as session:
        raw_buses = fetch_siri_pings(session, limit)
        line_refs = {
            bus["siri_route__line_ref"] for bus in raw_buses if bus.get("siri_route__line_ref")
        }
        route_lookup = lookup_route_details(session, line_refs)

    report = DeliveryReport(log)
    skipped = publish_events(make_producer(), raw_buses, route_lookup, report)

    log.info(
        "[OK] Produced %d events to '%s' (skipped: %d, failed: %d)",
        report.delivered,
        config.TRANSIT_TOPIC,
        skipped,
        report.failed,
    )
    return report.failed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--interval",
        type=float,
        default=float(os.getenv("BUS_INTERVAL_SEC", "0")),
        help="seconds between pulls; 0 = pull once and exit (default)",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=int(os.getenv("BUS_LIMIT", "150")),
        help="max GPS pings per pull",
    )
    args = parser.parse_args()
    setup_logging()
    raise SystemExit(run_job(lambda: run_producer(args.limit), args.interval, log))


if __name__ == "__main__":
    main()
