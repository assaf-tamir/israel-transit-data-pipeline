"""Spark Structured Streaming: Kafka `transit.buses` -> 5-minute line windows -> Elasticsearch.

For every bus line and 5-minute event-time window, this job computes:
    - number of GPS pings
    - average speed (km/h)
    - percentage of stopped pings
    - mean latitude/longitude (for live map placement)

Results are upserted into Elasticsearch's `transit-line-speed` index for live Kibana
and dashboard views ("which lines are slow right now?").

Key streaming design choices:
    - Event time + 20-minute watermark: OpenBus delivers pings 5-20 minutes late and pulls
      overlap, so Spark deduplicates by `event_id` within the 20-minute watermark and keeps
      each 5-minute window open for 20 minutes of event time before finalizing and evicting
      its state.
    - Stable grouping key (`line_ref`, 5-minute window): display labels (`line_number`,
      `operator_name`) are aggregated consistently rather than grouped on, so metadata updates
      never create competing documents for the same Elasticsearch `_id`.
    - Output mode `update` + deterministic document ID (`<line_ref>_<window_start>`): every
      micro-batch sends only the windows that changed, and Elasticsearch overwrites them.
    - Checkpointing stores Kafka offsets and stateful operator state so restarts resume cleanly.
      Adding or changing stateful operators (such as event-ID deduplication) requires starting
      from a fresh checkpoint directory.

The raw per-event index (`transit-buses`) stays with the lightweight Python sink
(`es_consumer.py`), which handles per-document errors and the DLQ; Spark is used where it
adds value: stateful, windowed aggregation.
"""

from __future__ import annotations

import json
import logging
import os

import requests
from pyspark.sql import DataFrame

from spark_jobs import transforms as tf
from spark_jobs.session import build_session, env

log = logging.getLogger("streaming_line_speed")

ES_URL = env("ES_URL", "http://elasticsearch:9200")
INDEX = env("LINE_SPEED_INDEX", "transit-line-speed")


def to_es_docs(rows: list[dict]) -> list[tuple[str, dict]]:
    """Convert Spark window rows into `(doc_id, es_document)` pairs."""
    docs: list[tuple[str, dict]] = []
    for row in rows:
        window_start = row["w"]["start"].isoformat() + "Z"
        doc = {
            "timestamp": window_start,
            "window_end": row["w"]["end"].isoformat() + "Z",
            "line_ref": row["line_ref"],
            "line_number": row["line_number"],
            "operator_name": row["operator_name"],
            "pings": row["pings"],
            "avg_speed_kmh": row["avg_speed_kmh"],
            "stopped_pct": row["stopped_pct"],
        }
        if row["lat"] is not None and row["lon"] is not None:
            doc["location"] = {"lat": row["lat"], "lon": row["lon"]}
        doc_id = f"{row['line_ref']}_{window_start}"
        docs.append((doc_id, doc))
    return docs


def write_batch(batch_df: DataFrame, batch_id: int) -> None:
    """Collect one micro-batch of updated windows and upsert them into Elasticsearch."""
    # Micro-batches of windows are small (lines x open windows), so one Bulk HTTP call
    # from the driver is simpler and safer than matching ES connector JARs.
    rows = [row.asDict(recursive=True) for row in batch_df.collect()]
    if not rows:
        return

    lines = [
        line
        for doc_id, doc in to_es_docs(rows)
        for line in (
            json.dumps({"index": {"_index": INDEX, "_id": doc_id}}),
            json.dumps(doc, ensure_ascii=False),
        )
    ]
    response = requests.post(
        f"{ES_URL}/_bulk",
        data=("\n".join(lines) + "\n").encode("utf-8"),
        headers={"Content-Type": "application/x-ndjson"},
        timeout=30,
    )
    response.raise_for_status()
    if response.json().get("errors"):
        # Raising fails the micro-batch so Spark retries it from the checkpoint.
        raise RuntimeError(f"Bulk errors in batch {batch_id}: {response.text[:500]}")
    log.info("Batch %d: upserted %d line windows", batch_id, len(rows))


def main() -> None:
    """Configure Spark and run the Kafka -> 5-minute windows -> Elasticsearch stream."""
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)-7s %(name)s | %(message)s",
    )
    logging.getLogger("py4j").setLevel(logging.WARNING)

    spark = build_session("transit-line-speed-stream")
    spark.sparkContext.setLogLevel("WARN")

    topic = env("TRANSIT_TOPIC", "transit.buses")
    kafka_stream = (
        spark.readStream.format("kafka")
        .option("kafka.bootstrap.servers", env("KAFKA_BOOTSTRAP", "kafka:29092"))
        .option("subscribe", topic)
        .option("startingOffsets", "earliest")
        .option("maxOffsetsPerTrigger", env("STREAM_MAX_OFFSETS", "5000"))
        .option("failOnDataLoss", "false")
        .load()
    )
    events = tf.parse_bus_events(kafka_stream).withWatermark("ts", tf.DEFAULT_WATERMARK)
    query = (
        tf.line_speed_windows(events)
        .writeStream.outputMode("update")
        .foreachBatch(write_batch)
        .option(
            "checkpointLocation",
            env("CHECKPOINT_DIR", f"/opt/spark/checkpoints/line_speed_v2/{topic}"),
        )
        .trigger(processingTime=env("STREAM_TRIGGER", "30 seconds"))
        .start()
    )
    log.info("Streaming %s -> %s/%s", topic, ES_URL, INDEX)
    query.awaitTermination()


if __name__ == "__main__":
    main()
