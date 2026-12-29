# NOTES — design decisions and findings

Why the pipeline is built the way it is. Each point is something we should be able to
explain at the project defense.

## 1. Delivery guarantees

- **Elasticsearch sink is at-least-once.** `enable.auto.commit` is off; offsets are
  committed only after the Bulk request succeeded. With auto-commit, Kafka could mark a
  message as read before it reached Elasticsearch, and a failed write would lose it
  silently (at-most-once).
- **Replays do not create duplicates** because every document has a deterministic `_id`
  (`vehicle_id + timestamp`). Re-indexing the same event
  overwrites it. That is why `docs.count` can be lower than the number of messages sent.
- **Retry vs. dead-letter.** Transport errors, HTTP 429 and 5xx are transient: retried
  with exponential backoff. If Elasticsearch stays down, the consumer stops *without
  committing*, so nothing is lost. Per-document errors such as a mapping conflict are
  permanent: retrying would loop forever, so the document goes to `pipeline.dlq` with the
  reason, and the stream continues.
- **Producers** use `enable.idempotence=true` + `acks=all`: broker-side retries cannot
  duplicate or drop an acknowledged message. Delivery callbacks count what the broker
  really acknowledged, instead of assuming `produce()` succeeded.

## 2. Landing zone (input of the batch layer)

- A **separate consumer group** (`transit-landing-sink`) writes raw messages to
  `data/landing/topic=<t>/dt=<date>/hour=<hour>/part-p<partition>-o<first>-o<last>.ndjson`.
  Separate group = independent offsets: an Elasticsearch outage does not stop the raw
  history from being stored, and vice versa.
- **Raw bytes, no parsing.** Even a malformed message is kept, so the batch layer can
  decide what to do with it. Cleaning and de-duplication belong to Silver.
- **Atomic write, then commit:** write `*.tmp` → `fsync` → `os.replace` → commit offsets.
  A crash between write and commit can replay the batch. Identical ranges within one
  processing hour overwrite the same file. Replays across hours or with different
  batch boundaries can create extra files. MongoDB keys pings by event ID.
- **`dt` / `hour` = processing time (UTC), not event time.** A late event lands in the
  folder of the hour it arrived. Downstream layers must partition by the event's own
  `timestamp`, not by the folder.

## 3. Producers

- **Loop mode** (`--interval N`) turns the one-shot scripts into long-running services for
  Docker. A failing pull (API timeout) is logged and retried on the next tick instead of
  killing the container.
- **GTFS route lookups are batched** (`line_refs` accepts a comma-separated list, 50 lines
  per request) and **cached for the life of the process**. Before: one HTTP request per
  line (~300 sequential requests, with timeouts). After: ~6 requests on the first run and
  only new lines afterwards.
- **Operator names come from GTFS `agency_name`**; the hardcoded dictionary is a fallback.
  This fixed operators that previously showed up as `Operator_<id>`.
- OpenBus ingests SIRI data with a delay, so each pull reads a 15-minute window that ends
  5 minutes ago. Consecutive windows overlap; deterministic ids absorb the overlap.

## 4. Configuration and operations

- All hosts, topics and batch sizes come from environment variables / `.env`
  (`common/config.py`), so the same code runs on the host and in Docker.
- Defaults use `127.0.0.1`, not `localhost`: on Windows `localhost` may resolve to `::1`
  first, and another local process can be listening there.
- Kibana data views (`transit-buses`, `transit-line-speed`, and `pipeline-logs` with
  display name `Pipeline logs`) and the live map (`Israel Live Buses Map`) are created
  by `setup_kibana.py` (saved-objects import with fixed ids, `overwrite=true`), so
  dashboards are reproducible and versioned in git.
- Healthchecks on Kafka, Elasticsearch and Kibana; services start only when their
  dependencies are healthy, and `es-sink` waits for the one-shot `setup` to finish.

## 5. Data sources: plan vs. actual & weather

OpenBus (Stride API) exposes both the **plan** (GTFS) and the **actual** service (SIRI),
which makes a real batch analysis possible, not just a live map:

| Question | Source |
| --- | --- |
| Was a planned ride actually driven? | `/rides_execution/list` — planned rides of a line with `actual_start_time` (`null` = missed ride). Requires `line_ref`. |
| How late was a bus at each stop? | planned: `/gtfs_ride_stops/list` (`arrival_time`); actual: `/siri_ride_stops/list` → `nearest_siri_vehicle_location_id` → that GPS point's `recorded_at_time` |
| Line / operator / stop dimensions | `/gtfs_routes/list` (incl. `agency_name`), `/gtfs_agencies/list`, `/gtfs_stops/list` |

**What the batch layer uses (and why).** `rides_execution` needs one request per line, so
the implementation joins the two underlying tables itself: `/gtfs_rides` (plan) and
`/siri_rides` (actual), batched by 20 lines per request. Filtering `siri_rides` by GTFS
date times out on the API side (statement timeout), while its `scheduled_start_time` is
indexed and fast, so the actual-rides window is a time range. Stop-level delays
(`/gtfs_ride_stops` vs. `/siri_ride_stops`, joined with `/gtfs_stops`) are implemented in
`batch/openbus.py` and `spark_jobs/transforms.py`, populating `dim_stop`,
`fact_ride_stop`, `agg_stop_daily`, and `v_stop_delays` for the Streamlit dashboard while
scoping extraction to the busiest lines (`BATCH_MAX_LINES`) to keep public API load
manageable.

**Weather enrichment (`Open-Meteo`, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)).**
Weather data from [Open-Meteo](https://open-meteo.com/) is ingested separately into MongoDB
(`transit_raw.weather_snapshots`) and `dwh.weather_hour` (`batch/weather.py`, `dags/transit_weather.py`,
`docker/postgres/sql/weather.sql`) under two distinct `source_kind` streams:
- **Historical archive (`source_kind='archive'`):** `transit_weather_archive` (daily at `04:15 UTC`)
  fetches hourly `precipitation` from the Archive API. Route comparison (`dashboard/comparison.py` ->
  `dashboard/data.py:fetch_optional_weather`) actively uses only `source_kind='archive'` hours,
  classifying `< 0.1 mm` as `dry`, `>= 0.1 mm` as `wet`, and preserving `None` as `unknown`.
- **Forecast ingestion (`source_kind='forecast'`):** `transit_weather_forecast` (hourly at `:10 UTC`)
  fetches `precipitation` and `precipitation_probability` from the Forecast API and append-versions rows
  by `fetched_at` with an anti-lookahead filter (`AS_OF_FORECAST_SQL`). Forecasts are **not** used in
  route comparison; they are stored for future as-of prediction extensions.

## 6. Batch layer (Mongo -> Spark -> MinIO + Postgres)

- **Raw zone in MongoDB, natural ids, upserts.** Every source row is stored as received
  with its own id as `_id` plus `service_date` / lineage fields. Re-running a day replaces
  documents instead of duplicating them (17,300 landing lines collapsed to 14,764 unique
  pings - the overlap between minute pulls).
- **Atomic replacement of a raw collection.** For GTFS and SIRI, the daily batch
  stages and counts the new documents, then publishes the other days and the
  staged date together using MongoDB `$unionWith` and `$out`. Each publication
  temporarily needs space for a copy of that collection. Keep a single writer
  as configured in Airflow. Atomicity applies to each collection individually.
- **Scope = the 60 busiest lines of the day** (`BATCH_MAX_LINES`), chosen from GPS pings.
  The whole country is tens of thousands of rides a day and the public API is slow; the
  scope makes a daily run take ~2 minutes. If the stream was down that day, the busiest
  lines of the latest day with pings are used.
- **Service day = Israel-local date with a 4-hour night tail.** GTFS night rides of day D
  start after midnight. Matching plan to actual is by `gtfs_ride_id`, so the tail cannot
  attach a ride to the wrong day. Landing folders are processing-time (UTC), so D-1..D+1
  are scanned and filtered by the event's local date.
- **Grain of `fact_ride` = one planned ride.** LEFT JOIN plan -> actual: no match = missed
  ride. If SIRI re-sent a journey, the row with the most complete duration wins.
- **Outliers are cleaned in Silver, not hidden by a looser check.** The first real run
  failed the data quality task: 23 rides had a SIRI duration of 600-1400 min for a
  40-75 min trip (the journey stayed "open"). Such a ride still counts as executed, but a
  duration above max(3 x planned, planned + 120 min) is set to NULL and flagged
  `duration_outlier`, so it does not distort delay averages (56 of 3,951 rides).
- **Partial days.** Rides that have not started yet are excluded, so running today's
  date for a demo does not report future rides as missed.
- **Dimensions never drop facts.** Lines/operators that appear in rides but not in GTFS
  routes get placeholder members ("Operator 99", line number = line_ref), and a real name
  is never overwritten by a placeholder in the SQL merge.
- **Load = staging + one SQL transaction.** Spark writes `staging.*` over JDBC, then one
  transaction upserts dimensions and replaces the day's facts. The merge runs
  [eight checks](spark_jobs/warehouse_checks.py) before commit. A failure rolls
  back PostgreSQL. MongoDB and MinIO publish separately.
- **Stop reruns.** Disabling stop ingestion preserves existing stops. If a new
  plan drops their parent rides, rerun with stop ingestion enabled. Enabled
  ingestion clears the stop partitions for a day when there are no planned
  stops. Missing arrival observations alone leave the planned stops in place.
- **Lake layout.** `s3a://lake/silver/vehicle_pings/service_date=/operator_ref=`,
  `silver/rides/service_date=`, `gold/agg_line_daily/service_date=` with dynamic partition
  overwrite - a re-run rewrites only that day. One bucket with zone prefixes instead of
  one bucket per zone; the raw zone is MongoDB, as planned in the roadmap.
- **No Python UDFs** in Spark transformations: built-in functions only, so executors never
  need our code and nothing leaves the JVM. The transformations are pure functions,
  unit-tested on a local SparkSession inside the cluster image (`scripts/test_spark.sh`).

## 7. Streaming with Spark

- **Spark does the windowed aggregation; the Python sink stays.** The roadmap said
  "replace the Python consumer with Spark". Per-event indexing with per-document error
  handling and a DLQ is simpler and more robust in the Python sink; Spark adds value for
  stateful windows: pings, average speed and stopped share per line per 5 minutes.
- **Event time and a 20-minute watermark.** Overlapping pulls can repeat a GPS
  event. Spark deduplicates by event ID before grouping on line and window.
  Missing speed contributes to the ping count only. A measured zero counts as stopped.
- **Checkpoint upgrade.** The new query starts in
  `/opt/spark/checkpoints/line_speed_v2/<topic>`. Keep the old checkpoint for
  rollback. On first start Spark replays retained Kafka messages from the earliest
  available offset. It can overwrite the matching Elasticsearch windows. Verify
  coverage of the oldest retained window before comparing it to historical data.
- **`update` mode + deterministic `_id` (line + window start)** makes every re-sent window an
  overwrite in Elasticsearch. Offsets and window state live in the checkpoint volume, so a
  restart resumes without re-reading the topic.
- `foreachBatch` + Bulk API instead of the elasticsearch-spark connector: a micro-batch is
  small (lines x open windows), and it avoids pinning a connector jar to the ES version.

## 8. Platform choices

- **One Dockerfile for Spark and Airflow** (`docker/Dockerfile.spark`): the batch driver
  runs inside the Airflow scheduler and the executors on the Spark worker; both must have
  the same Spark (3.5.3), Python minor version (3.10) and connector jars. Jars are resolved
  once at build time, never downloaded at runtime. The default `apache/spark:3.5.3-python3`
  image ships Python 3.8, which is why the `java17` variant is used.
- **MinIO image**: upstream stopped publishing images on Docker Hub; the community build
  `pgsty/minio` runs the same MinIO server.
- With no profiles enabled, `docker compose up` runs streaming only (~4 GB RAM).
  The `batch` profile adds MongoDB, PostgreSQL, MinIO, Spark, Airflow, Streamlit and
  FastAPI. The `spark` profile adds the streaming job. Running
  `docker compose --profile dashboard up -d dashboard` starts Streamlit, FastAPI,
  PostgreSQL and Elasticsearch. Use `docker compose --profile api up -d api` for
  FastAPI and PostgreSQL alone. Batch, Spark and the dashboard share the PostgreSQL
  connection settings `DWH_HOST` and `DWH_PORT`.
- **Logs to Elasticsearch** from a small logging handler (buffered, background thread,
  bounded buffer, drops with one stderr warning if ES is down) rather than a Filebeat
  sidecar: no extra container, and the records keep their structure (service, logger, level).

## 9. Known limitations

- Each pull is capped (`BUS_LIMIT`, default 500 in Docker) and the API returns the
  *first* N pings of the window, so the live map is a sample, not every bus.
- `traffic_status` is derived from instantaneous speed only; a bus standing at a stop
  is `STOPPED`, not necessarily congested.
- SIRI `duration_minutes` is measured between the first and last GPS report of a ride, so
  it can include layover time at the terminal; the duration delta is an upper bound of
  the real delay. Stop-level arrival delays (`fact_ride_stop` / `agg_stop_daily`) give a
  more precise per-stop view, though SIRI stop observation coverage varies by day and line.
- The batch analyses the 60 busiest lines per day, not the whole network.

See [README_v2.md](README_v2.md) for setup and [docs/results_v2.md](docs/results_v2.md) for verified dataset results.
