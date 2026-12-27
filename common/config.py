"""Central runtime configuration shared across producers, consumers, batch jobs, and setup scripts.

Every setting reads from environment variables (or the `.env` file in the project root) with
safe local-development defaults, so the exact same code runs on your laptop and inside Docker
without editing any source files.
"""

from __future__ import annotations

import os

from dotenv import load_dotenv

load_dotenv()

# --- Connections (Kafka, Elasticsearch, Kibana) ---
# Use 127.0.0.1 instead of localhost: on Windows, "localhost" can resolve to IPv6 (::1) first,
# while Kafka and Elasticsearch inside Docker listen on IPv4.
KAFKA_BOOTSTRAP = os.getenv("KAFKA_BOOTSTRAP", "127.0.0.1:9092")
ES_URL = os.getenv("ES_URL", "http://127.0.0.1:9200")
KIBANA_URL = os.getenv("KIBANA_URL", "http://127.0.0.1:5601")

# --- Streaming Topics & Elasticsearch Indices ---
TRANSIT_TOPIC = os.getenv("TRANSIT_TOPIC", "transit.buses")
# Messages the sink could not index (bad JSON, missing id, mapping errors) are routed here
# instead of crashing the consumer or disappearing silently.
DLQ_TOPIC = os.getenv("DLQ_TOPIC", "pipeline.dlq")

TRANSIT_INDEX = os.getenv("TRANSIT_INDEX", "transit-buses")
# 5-minute line speed aggregates produced by the Spark Structured Streaming job.
LINE_SPEED_INDEX = os.getenv("LINE_SPEED_INDEX", "transit-line-speed")

# --- Kafka Consumer Tuning ---
CONSUMER_GROUP = os.getenv("CONSUMER_GROUP", "transit-es-sink")
LANDING_GROUP = os.getenv("LANDING_GROUP", "transit-landing-sink")
BATCH_SIZE = int(os.getenv("BATCH_SIZE", "50"))
FLUSH_INTERVAL_SEC = float(os.getenv("FLUSH_INTERVAL_SEC", "2.0"))

# --- Logging ---
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO")
# Optional log shipping to Elasticsearch (enabled in docker-compose for pipeline containers).
LOG_TO_ES = os.getenv("LOG_TO_ES", "false").lower() == "true"
LOG_INDEX = os.getenv("LOG_INDEX", "pipeline-logs")
SERVICE_NAME = os.getenv("SERVICE_NAME", "local")

# --- Batch Layer (MongoDB Raw Zone & Postgres Warehouse) ---
# Defaults match the exposed host ports in docker-compose.yml for local development.
MONGO_URI = os.getenv("MONGO_URI", "mongodb://etl:etl_dev_password@127.0.0.1:27018/transit_raw")
MONGO_RAW_DB = os.getenv("MONGO_RAW_DB", "transit_raw")

DWH_HOST = os.getenv("DWH_HOST", "127.0.0.1")
DWH_PORT = int(os.getenv("DWH_PORT", "5434"))
DWH_DB = os.getenv("DWH_DB", "transit_dwh")
DWH_USER = os.getenv("DWH_USER", "etl_writer")
DWH_PASSWORD = os.getenv("DWH_PASSWORD", "etl_dev_password")

# --- Landing Zone & API Volume Limits ---
LANDING_DIR = os.getenv("LANDING_DIR", "data/landing")
# How many of the busiest lines (ranked by GPS pings on that day) the daily batch analyses.
BATCH_MAX_LINES = int(os.getenv("BATCH_MAX_LINES", "60"))

# Optional fixed line set, e.g. "10001,10002". Day-over-day trends are only comparable when
# every day covers the same lines; otherwise each day uses its own busiest lines.
BATCH_LINE_REFS = [int(x) for x in os.getenv("BATCH_LINE_REFS", "").split(",") if x.strip()]

# Subset of the analysed lines to extract stop-level arrival delays for (API volume control).
BATCH_STOP_MAX_LINES = int(os.getenv("BATCH_STOP_MAX_LINES", "10"))
