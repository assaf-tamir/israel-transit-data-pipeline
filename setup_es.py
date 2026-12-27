"""Bootstrap script: creates the 3 Elasticsearch indices with explicit field mappings.

Indices created:
  1. `transit-buses` — live bus GPS pings written by `es_consumer.py`.
  2. `transit-line-speed` — 5-minute line speed aggregates written by Spark Structured Streaming.
  3. `pipeline-logs` — centralized Python service logs shipped by `common/es_logging.py`.

Why explicit mappings matter:
  Without up-front mappings, Elasticsearch guesses types from the first document — which would
  store `location` as plain floats instead of a `geo_point` (breaking Kibana maps) and strings
  as tokenized `text` instead of `keyword` (breaking exact filters and aggregations).

Idempotent: any index that already exists is skipped safely.
"""

from __future__ import annotations

import logging

from common import config
from common.http import http_session
from common.infra import setup_logging

log = logging.getLogger("setup_es")

INDICES = {
    config.TRANSIT_INDEX: {
        "mappings": {
            "properties": {
                "event_id": {"type": "keyword"},
                "timestamp": {"type": "date"},
                "operator_id": {"type": "integer"},
                "line_ref": {"type": "integer"},
                "operator_name": {"type": "keyword"},
                "line_number": {"type": "keyword"},
                "route_name": {"type": "text", "fields": {"keyword": {"type": "keyword"}}},
                "vehicle_id": {"type": "keyword"},
                "velocity_kmh": {"type": "integer"},
                "traffic_status": {"type": "keyword"},
                "location": {"type": "geo_point"},
            }
        }
    },
    config.LINE_SPEED_INDEX: {
        "mappings": {
            "properties": {
                "timestamp": {"type": "date"},  # 5-minute window start
                "window_end": {"type": "date"},
                "line_ref": {"type": "integer"},
                "line_number": {"type": "keyword"},
                "operator_name": {"type": "keyword"},
                "pings": {"type": "integer"},
                "avg_speed_kmh": {"type": "float"},
                "stopped_pct": {"type": "float"},
                "location": {"type": "geo_point"},
            }
        }
    },
    config.LOG_INDEX: {
        "mappings": {
            "properties": {
                "@timestamp": {"type": "date"},
                "service": {"type": "keyword"},
                "level": {"type": "keyword"},
                "logger": {"type": "keyword"},
                "message": {"type": "text"},
                "exception": {"type": "text"},
            }
        }
    },
}


def create_indices() -> None:
    """Create any missing Elasticsearch indices using the explicit mappings above."""
    setup_logging()
    with http_session(retries=5) as session:
        for index_name, body in INDICES.items():
            exists_response = session.head(f"{config.ES_URL}/{index_name}", timeout=10)
            if exists_response.status_code == 200:
                log.info("[SKIP] Index '%s' already exists", index_name)
                continue

            response = session.put(f"{config.ES_URL}/{index_name}", json=body, timeout=10)
            response.raise_for_status()
            log.info("[OK] Created index '%s' with geo_point mapping", index_name)


if __name__ == "__main__":
    create_indices()
