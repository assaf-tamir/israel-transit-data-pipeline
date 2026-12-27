"""Bootstrap script: creates Kibana Data Views and the Israel Live Buses Map as code.

How it works step by step:
  1. Wait until Kibana's `/api/status` reports `available`.
  2. Build 4 Kibana Saved Objects in Python: 3 Data Views (`pipeline-logs`, `transit-buses`,
     `transit-line-speed`) and 1 Live Buses Map colored by `traffic_status`.
  3. Import them via Kibana's Saved Objects API with `overwrite=true`.

Because every object has a fixed ID and `overwrite=true`, re-running this script is idempotent
and reproduces the exact same Kibana UI without manual clicking.
"""

from __future__ import annotations

import json
import logging
import time

from common import config
from common.http import http_session
from common.infra import setup_logging

log = logging.getLogger("setup_kibana")

KIBANA_URL = config.KIBANA_URL
# Kibana requires the `kbn-xsrf` header on write API calls to protect against CSRF.
HEADERS = {"kbn-xsrf": "setup_kibana"}

BASEMAP = {
    "id": "basemap",
    "type": "EMS_VECTOR_TILE",
    "label": None,
    "sourceDescriptor": {"type": "EMS_TMS", "isAutoSelect": True, "lightModeDefault": "road_map"},
    "style": {"type": "EMS_VECTOR_TILE"},
    "visible": True,
    "alpha": 1,
    "minZoom": 0,
    "maxZoom": 24,
    "includeInFitToBounds": True,
}


def _data_view(view_id: str, name: str, time_field: str) -> dict:
    """Build one Kibana Data View (index-pattern) saved object."""
    return {
        "type": "index-pattern",
        "id": view_id,
        "attributes": {"title": view_id, "name": name, "timeFieldName": time_field},
    }


def live_buses_map() -> dict:
    """Build the Israel Live Buses Kibana Map saved object."""
    buses_layer = {
        "id": "buses",
        "type": "GEOJSON_VECTOR",
        "label": "Buses (by traffic status)",
        "sourceDescriptor": {
            "type": "ES_SEARCH",
            "id": "buses-source",
            "geoField": "location",
            "scalingType": "LIMIT",
            "sortField": "timestamp",
            "sortOrder": "desc",
            "tooltipProperties": [
                "line_number",
                "route_name",
                "operator_name",
                "velocity_kmh",
                "traffic_status",
            ],
            "applyGlobalQuery": True,
            "applyGlobalTime": True,
            "indexPatternRefName": "layer_1_source_index_pattern",
        },
        "style": {
            "type": "VECTOR",
            "properties": {
                "fillColor": {
                    "type": "DYNAMIC",
                    "options": {
                        "field": {"name": "traffic_status", "origin": "source"},
                        "type": "CATEGORICAL",
                        "useCustomColorPalette": True,
                        "customColorPalette": [
                            {"stop": None, "color": "#999999"},
                            {"stop": "FLOWING", "color": "#54B399"},
                            {"stop": "CONGESTED", "color": "#D6BF57"},
                            {"stop": "STOPPED", "color": "#E7664C"},
                        ],
                        "colorCategory": "palette_0",
                    },
                },
                "lineColor": {"type": "STATIC", "options": {"color": "#FFFFFF"}},
                "lineWidth": {"type": "STATIC", "options": {"size": 1}},
                "iconSize": {"type": "STATIC", "options": {"size": 6}},
                "symbolizeAs": {"options": {"value": "circle"}},
            },
            "isTimeAware": True,
        },
        "visible": True,
        "alpha": 0.9,
        "minZoom": 0,
        "maxZoom": 24,
        "includeInFitToBounds": True,
    }
    map_state = {
        "zoom": 7,
        "center": {"lon": 34.9, "lat": 31.8},
        "timeFilters": {"from": "now-24h", "to": "now"},
        "refreshConfig": {"isPaused": False, "interval": 30000},
        "query": {"query": "", "language": "kuery"},
        "filters": [],
        "settings": {"autoFitToDataBounds": False},
    }
    return {
        "type": "map",
        "id": "israel-live-buses",
        "attributes": {
            "title": "Israel Live Buses Map",
            "description": "Created by setup_kibana.py",
            "layerListJSON": json.dumps([BASEMAP, buses_layer]),
            "mapStateJSON": json.dumps(map_state),
            "uiStateJSON": json.dumps({"isLayerTOCOpen": True, "openTOCDetails": []}),
        },
        "references": [
            {
                "name": "layer_1_source_index_pattern",
                "type": "index-pattern",
                "id": config.TRANSIT_INDEX,
            }
        ],
    }


def saved_objects() -> list[dict]:
    """Return all Kibana saved objects (3 Data Views + 1 Live Buses Map)."""
    return [
        _data_view(config.LOG_INDEX, "Pipeline logs", "@timestamp"),
        _data_view(config.TRANSIT_INDEX, config.TRANSIT_INDEX, "timestamp"),
        _data_view(config.LINE_SPEED_INDEX, config.LINE_SPEED_INDEX, "timestamp"),
        live_buses_map(),
    ]


def wait_for_kibana(session, timeout_sec: float = 180) -> None:
    """Poll Kibana's status endpoint until it reports `available` or the timeout expires."""
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        try:
            response = session.get(f"{KIBANA_URL}/api/status", timeout=5)
            if response.ok and response.json()["status"]["overall"]["level"] == "available":
                return
        except Exception:
            # Kibana is still booting (connection refused, 503, or incomplete JSON).
            pass
        log.info("Waiting for Kibana at %s ...", KIBANA_URL)
        time.sleep(5)
    raise SystemExit(f"Kibana not available at {KIBANA_URL} after {timeout_sec}s")


def main() -> None:
    """Wait for Kibana and import all Data Views and Maps idempotently."""
    setup_logging()
    ndjson = "\n".join(json.dumps(obj) for obj in saved_objects()) + "\n"
    with http_session(retries=2) as session:
        wait_for_kibana(session)
        response = session.post(
            f"{KIBANA_URL}/api/saved_objects/_import",
            params={"overwrite": "true"},
            headers=HEADERS,
            files={"file": ("objects.ndjson", ndjson.encode("utf-8"), "application/ndjson")},
            timeout=30,
        )
    response.raise_for_status()
    result = response.json()
    if not result.get("success"):
        raise SystemExit(f"Kibana import failed: {json.dumps(result.get('errors'))[:1000]}")
    log.info("[OK] Imported %d Kibana objects (3 data views + 1 map)", result["successCount"])
    log.info("Open %s/app/maps", KIBANA_URL)


if __name__ == "__main__":
    main()
