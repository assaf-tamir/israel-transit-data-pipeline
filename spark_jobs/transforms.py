"""Pure Spark DataFrame transformations (no I/O), shared by batch, streaming, and tests.

Data flows through the standard Medallion architecture:
    - Bronze (raw):    Unmodified source documents loaded from MongoDB or Kafka.
    - Silver (clean):  Typed, deduplicated, joined tables (`silver_pings`, `silver_rides`,
                       `silver_ride_stops`).
    - Gold (serving):  Star-schema dimensions (`dim_operator`, `dim_line`, `dim_stop`),
                       facts (`fact_ride`, `fact_ride_stop`), and daily KPI aggregates
                       (`agg_line_daily`, `agg_stop_daily`).

Only built-in Spark SQL functions are used (no Python UDFs), so all transformations run
natively inside the JVM and Spark worker containers never need this Python module on their
classpath.
"""

from __future__ import annotations

from pyspark.sql import Column, DataFrame, Window
from pyspark.sql import functions as F

LOCAL_TZ = "Asia/Jerusalem"
UNKNOWN = "UNKNOWN"
DEFAULT_WATERMARK = "20 minutes"

# SIRI sometimes keeps a journey "open" for hours after the bus finished (seen in real data:
# 600-1400 min for a 50 min ride). A duration above max(3 x planned, planned + 120 min) is
# treated as a reporting artefact: the ride still counts as executed, but its duration is
# excluded from delay KPIs.
OUTLIER_FACTOR = 3.0
OUTLIER_EXTRA_MIN = 120.0

# Stop-level arrival quality bounds: ignore GPS points > 200m from the stop and flag
# extreme arrival delays outside [-30, +120] min as reporting artefacts.
MAX_STOP_GPS_DISTANCE_M = 200.0
STOP_DELAY_MIN_BOUND = -30.0
STOP_DELAY_MAX_BOUND = 120.0

# Stop-level On-Time Performance (OTP) thresholds and tail-latency quantile.
ON_TIME_EARLY_MIN = -2.0
ON_TIME_LATE_MIN = 5.0
P90_QUANTILE = 0.9


def _minutes_between(start: Column, end: Column) -> Column:
    """Return `(end - start)` in minutes, rounded to one decimal place."""
    return F.round((F.unix_timestamp(end) - F.unix_timestamp(start)) / 60.0, 1)


def _latest_per_key(df: DataFrame, keys: str | list[str], *order: Column) -> DataFrame:
    """Keep only the single best row per key(s) according to `order`."""
    key_cols = [keys] if isinstance(keys, str) else keys
    window = Window.partitionBy(*key_cols).orderBy(*order)
    return (
        df.withColumn("_row_num", F.row_number().over(window))
        .where("_row_num = 1")
        .drop("_row_num")
    )


def _dwh_keys() -> tuple[Column, Column, Column]:
    """Standard `(date_key, line_key, operator_key)` columns for Gold star-schema tables."""
    return (
        F.date_format("service_date", "yyyyMMdd").cast("int").alias("date_key"),
        F.col("line_ref").alias("line_key"),
        F.col("operator_ref").alias("operator_key"),
    )


# ---------------------------------------------------------------- silver


def silver_pings(raw: DataFrame) -> DataFrame:
    """Clean raw GPS pings into one typed row per event (replays and duplicates removed)."""
    return (
        raw.select(
            F.col("event_id").cast("string"),
            F.to_timestamp("timestamp").alias("ts"),
            F.col("service_date").cast("date"),
            F.col("line_ref").cast("int"),
            F.col("operator_id").cast("int").alias("operator_ref"),
            F.col("vehicle_id").cast("string"),
            F.col("velocity_kmh").cast("double"),
            F.col("traffic_status").cast("string"),
            F.col("lat").cast("double"),
            F.col("lon").cast("double"),
        )
        .where(F.col("event_id").isNotNull() & F.col("ts").isNotNull())
        .dropDuplicates(["event_id"])
    )


def _deduplicate_actual_rides(actual: DataFrame, plan: DataFrame) -> DataFrame:
    """Resolve each actual SIRI ride to today's `gtfs_ride_id` and keep the best report."""
    resolved_key = F.col("gtfs_ride_id").cast("long")
    if "route_gtfs_ride_id" in actual.columns:
        # SIRI's primary `gtfs_ride_id` can point to another day; fall back to
        # `route_gtfs_ride_id` unless it exists in today's planned rides.
        plan_ids = plan.select(F.col("gtfs_ride_id").alias("_plan_gtfs_id"))
        actual = actual.join(plan_ids, resolved_key == plan_ids["_plan_gtfs_id"], "left")
        resolved_key = F.coalesce(F.col("_plan_gtfs_id"), F.col("route_gtfs_ride_id").cast("long"))

    scheduled_start = (
        F.to_timestamp("scheduled_start_time")
        if "scheduled_start_time" in actual.columns
        else F.lit(None).cast("timestamp")
    )
    actual_keyed = actual.select(
        resolved_key.alias("gtfs_ride_id"),
        F.col("id").cast("long").alias("siri_ride_id"),
        F.col("vehicle_ref").cast("string").alias("vehicle_ref"),
        F.col("duration_minutes").cast("double").alias("actual_duration_min"),
        scheduled_start.alias("_scheduled_start"),
    ).where(F.col("gtfs_ride_id").isNotNull())

    start_gap = F.abs(F.unix_timestamp("_scheduled_start") - F.unix_timestamp("planned_start"))
    # Prefer a reported duration, then the closest scheduled start, then the newest ride.
    return _latest_per_key(
        actual_keyed.join(plan.select("gtfs_ride_id", "planned_start"), "gtfs_ride_id"),
        "gtfs_ride_id",
        F.col("actual_duration_min").isNull().asc(),
        start_gap.asc_nulls_last(),
        F.col("siri_ride_id").desc(),
    ).drop("_scheduled_start", "planned_start")


def silver_rides(planned: DataFrame, actual: DataFrame) -> DataFrame:
    """Join planned GTFS rides with actual SIRI rides on `gtfs_ride_id`.

    Grain: one row per planned ride. A planned ride with no SIRI match is a missed ride.
    Extreme durations are flagged (`duration_outlier`) and nulled out so they cannot skew
    average delay KPIs.
    """
    plan = planned.select(
        F.col("id").cast("long").alias("gtfs_ride_id"),
        F.col("service_date").cast("date"),
        F.col("gtfs_route__line_ref").cast("int").alias("line_ref"),
        F.col("gtfs_route__operator_ref").cast("int").alias("operator_ref"),
        F.to_timestamp("start_time").alias("planned_start"),
        F.to_timestamp("end_time").alias("planned_end"),
    ).dropDuplicates(["gtfs_ride_id"])

    rides = plan.join(_deduplicate_actual_rides(actual, plan), "gtfs_ride_id", "left")
    planned_duration = _minutes_between(F.col("planned_start"), F.col("planned_end"))
    outlier_limit = F.greatest(
        planned_duration * OUTLIER_FACTOR, planned_duration + OUTLIER_EXTRA_MIN
    )
    is_outlier = F.coalesce(F.col("actual_duration_min") > outlier_limit, F.lit(False))
    actual_duration = F.when(is_outlier, F.lit(None)).otherwise(F.col("actual_duration_min"))
    return rides.select(
        "gtfs_ride_id",
        "service_date",
        "line_ref",
        "operator_ref",
        "planned_start",
        "planned_end",
        planned_duration.alias("planned_duration_min"),
        F.hour(F.from_utc_timestamp("planned_start", LOCAL_TZ)).alias("planned_start_hour"),
        F.col("siri_ride_id").isNotNull().alias("is_executed"),
        "siri_ride_id",
        "vehicle_ref",
        actual_duration.alias("actual_duration_min"),
        F.round(actual_duration - planned_duration, 1).alias("duration_delta_min"),
        is_outlier.alias("duration_outlier"),
    )


# ---------------------------------------------------------------- gold: dimensions


def dim_operator(routes: DataFrame, rides: DataFrame) -> DataFrame:
    """Build the operator dimension with placeholder rows for any ID missing from routes."""
    named = _latest_per_key(
        routes.select(
            F.col("operator_ref").cast("int").alias("operator_key"),
            F.col("agency_name").alias("operator_name"),
            F.col("date").alias("_date"),
        ).where("operator_key IS NOT NULL AND operator_name IS NOT NULL"),
        "operator_key",
        F.col("_date").desc(),
    ).drop("_date")

    # left_anti returns operator IDs present in facts but absent from `named`, so we can
    # create placeholder dimension rows and prevent foreign-key violations in Postgres.
    unknown = (
        rides.select(F.col("operator_ref").alias("operator_key"))
        .distinct()
        .join(named, "operator_key", "left_anti")
        .withColumn("operator_name", F.concat(F.lit("Operator "), F.col("operator_key")))
    )
    return named.unionByName(unknown)


def dim_line(routes: DataFrame, rides: DataFrame) -> DataFrame:
    """Build the bus-line dimension with placeholder rows for any line missing from routes."""
    named = _latest_per_key(
        routes.select(
            F.col("line_ref").cast("int").alias("line_key"),
            F.col("operator_ref").cast("int").alias("operator_key"),
            F.col("route_short_name").cast("string").alias("line_number"),
            F.col("route_long_name").cast("string").alias("route_name"),
            F.col("route_mkt").cast("string"),
            F.col("route_direction").cast("string"),
            F.col("date").alias("_date"),
        ).where("line_key IS NOT NULL"),
        "line_key",
        F.col("_date").desc(),
    ).drop("_date")

    # left_anti finds lines present in `rides` that had no GTFS route metadata for the day.
    unknown = (
        rides.select(
            F.col("line_ref").alias("line_key"), F.col("operator_ref").alias("operator_key")
        )
        .dropDuplicates(["line_key"])
        .join(named, "line_key", "left_anti")
        .select(
            "line_key",
            "operator_key",
            F.col("line_key").cast("string").alias("line_number"),
            F.lit(None).cast("string").alias("route_name"),
            F.lit(None).cast("string").alias("route_mkt"),
            F.lit(None).cast("string").alias("route_direction"),
        )
    )
    return named.unionByName(unknown)


# ---------------------------------------------------------------- gold: facts


def fact_ride(rides: DataFrame) -> DataFrame:
    """Shape Silver rides into the star-schema `dwh.fact_ride` layout."""
    return rides.select(
        "gtfs_ride_id",
        *_dwh_keys(),
        "planned_start",
        "planned_end",
        "planned_duration_min",
        "planned_start_hour",
        "is_executed",
        "siri_ride_id",
        "vehicle_ref",
        "actual_duration_min",
        "duration_delta_min",
        "duration_outlier",
    )


def _speed_metrics():
    """Use the same measured speeds for both the mean and stopped share."""
    speed = F.when(F.coalesce(F.col("traffic_status"), F.lit("")) != UNKNOWN, F.col("velocity_kmh"))
    return speed, (speed == 0).cast("double")


def agg_line_daily(rides: DataFrame, pings: DataFrame) -> DataFrame:
    """Aggregate daily KPIs per line: missed-ride rates from rides + speed metrics from GPS."""
    ride_kpis = rides.groupBy("service_date", "line_ref", "operator_ref").agg(
        F.count("*").cast("int").alias("planned_rides"),
        F.sum(F.col("is_executed").cast("int")).cast("int").alias("executed_rides"),
        F.round(F.avg("duration_delta_min"), 1).alias("avg_duration_delta_min"),
    )
    speed, stopped_flag = _speed_metrics()
    gps_kpis = (
        pings.where("line_ref IS NOT NULL")
        .groupBy("service_date", "line_ref")
        .agg(
            F.count("*").cast("int").alias("gps_pings"),
            F.round(F.avg(speed), 1).alias("avg_speed_kmh"),
            F.round(100.0 * F.avg(stopped_flag), 2).alias("stopped_pct"),
        )
    )
    return ride_kpis.join(gps_kpis, ["service_date", "line_ref"], "left").select(
        *_dwh_keys(),
        "planned_rides",
        "executed_rides",
        (F.col("planned_rides") - F.col("executed_rides")).alias("missed_rides"),
        F.round(
            100.0 * (F.col("planned_rides") - F.col("executed_rides")) / F.col("planned_rides"),
            2,
        ).alias("missed_pct"),
        "avg_duration_delta_min",
        F.coalesce("gps_pings", F.lit(0)).alias("gps_pings"),
        "avg_speed_kmh",
        "stopped_pct",
    )


# ---------------------------------------------------------------- stop-level delays


def _clean_planned_stops(planned_stops: DataFrame) -> DataFrame:
    """Select, cast, filter, and deduplicate planned GTFS stop schedules."""
    return (
        planned_stops.select(
            F.col("id").cast("long").alias("gtfs_ride_stop_id"),
            F.col("gtfs_ride_id").cast("long"),
            F.col("stop_sequence").cast("int"),
            F.to_timestamp("arrival_time").alias("planned_arrival"),
            F.col("gtfs_stop__code").cast("int").alias("stop_key"),
            F.col("gtfs_stop__name").cast("string").alias("stop_name"),
            F.col("gtfs_stop__city").cast("string").alias("city"),
            F.col("gtfs_stop__lat").cast("double").alias("lat"),
            F.col("gtfs_stop__lon").cast("double").alias("lon"),
        )
        .where(
            F.col("gtfs_ride_stop_id").isNotNull()
            & F.col("gtfs_ride_id").isNotNull()
            & F.col("stop_sequence").isNotNull()
            & F.col("stop_key").isNotNull()
            & F.col("planned_arrival").isNotNull()
        )
        .dropDuplicates(["gtfs_ride_stop_id"])
    )


def _clean_actual_stops(actual_stops: DataFrame) -> DataFrame:
    """Keep the closest valid GPS arrival per `(siri_ride_id, stop_sequence)`."""
    valid = actual_stops.select(
        F.col("siri_ride_id").cast("long"),
        F.col("order").cast("int").alias("stop_sequence"),
        F.to_timestamp("nearest_siri_vehicle_location__recorded_at_time").alias("actual_arrival"),
        F.col("nearest_siri_vehicle_location__distance_from_siri_ride_stop_meters")
        .cast("double")
        .alias("gps_distance_m"),
    ).where(
        F.col("siri_ride_id").isNotNull()
        & F.col("stop_sequence").isNotNull()
        & F.col("actual_arrival").isNotNull()
        & (F.col("gps_distance_m").isNull() | (F.col("gps_distance_m") <= MAX_STOP_GPS_DISTANCE_M))
    )
    return _latest_per_key(
        valid,
        ["siri_ride_id", "stop_sequence"],
        F.col("gps_distance_m").asc_nulls_last(),
        F.col("actual_arrival").asc_nulls_last(),
    )


def silver_ride_stops(
    planned_stops: DataFrame, actual_stops: DataFrame, rides: DataFrame
) -> DataFrame:
    """Join planned GTFS stops to executed SIRI stops on `(siri_ride_id, stop_sequence)`.

    Inner-joining with `rides` keeps only rides present in `fact_ride` and attaches the
    canonical `siri_ride_id`, `line_ref`, and `operator_ref`.
    """
    plan = _clean_planned_stops(planned_stops)
    actual_deduped = _clean_actual_stops(actual_stops)

    joined = plan.join(
        rides.select("gtfs_ride_id", "siri_ride_id", "service_date", "line_ref", "operator_ref"),
        "gtfs_ride_id",
        "inner",
    ).join(actual_deduped, ["siri_ride_id", "stop_sequence"], "left")

    raw_delay = _minutes_between(F.col("planned_arrival"), F.col("actual_arrival"))
    is_outlier = F.coalesce(
        (raw_delay < STOP_DELAY_MIN_BOUND) | (raw_delay > STOP_DELAY_MAX_BOUND),
        F.lit(False),
    )
    arrival_delay = F.when(is_outlier, F.lit(None)).otherwise(raw_delay)
    return joined.select(
        "gtfs_ride_stop_id",
        "gtfs_ride_id",
        "service_date",
        "line_ref",
        "operator_ref",
        "stop_key",
        "stop_name",
        "city",
        "lat",
        "lon",
        "stop_sequence",
        "planned_arrival",
        F.hour(F.from_utc_timestamp("planned_arrival", LOCAL_TZ)).alias("planned_arrival_hour"),
        "actual_arrival",
        F.round("gps_distance_m", 1).alias("gps_distance_m"),
        arrival_delay.alias("arrival_delay_min"),
        F.col("actual_arrival").isNotNull().alias("is_observed"),
        is_outlier.alias("delay_outlier"),
    )


def dim_stop(ride_stops: DataFrame) -> DataFrame:
    """Build one dimension row per physical stop (Ministry of Transport stop code)."""
    # Prefer rows that have a non-null stop name and city before falling back to latest ID.
    deduped = _latest_per_key(
        ride_stops.select("stop_key", "stop_name", "city", "lat", "lon", "gtfs_ride_stop_id"),
        "stop_key",
        F.col("stop_name").isNotNull().desc(),
        F.col("city").isNotNull().desc(),
        F.col("gtfs_ride_stop_id").desc(),
    )
    return deduped.select(
        "stop_key",
        F.coalesce("stop_name", F.concat(F.lit("Stop "), F.col("stop_key"))).alias("stop_name"),
        "city",
        F.round("lat", 6).alias("lat"),
        F.round("lon", 6).alias("lon"),
    )


def fact_ride_stop(ride_stops: DataFrame) -> DataFrame:
    """Shape Silver ride stops into the star-schema `dwh.fact_ride_stop` layout."""
    return ride_stops.select(
        "gtfs_ride_stop_id",
        "gtfs_ride_id",
        *_dwh_keys(),
        "stop_key",
        "stop_sequence",
        "planned_arrival",
        "planned_arrival_hour",
        "actual_arrival",
        "gps_distance_m",
        "arrival_delay_min",
        "is_observed",
        "delay_outlier",
    )


def agg_stop_daily(ride_stops: DataFrame) -> DataFrame:
    """Aggregate daily arrival delay and On-Time Performance KPIs per `(line, stop, date)`."""
    has_valid_delay = F.col("arrival_delay_min").isNotNull()
    on_time = (
        has_valid_delay & F.col("arrival_delay_min").between(ON_TIME_EARLY_MIN, ON_TIME_LATE_MIN)
    ).cast("int")
    late_5m = (has_valid_delay & (F.col("arrival_delay_min") > ON_TIME_LATE_MIN)).cast("int")
    valid_delay_count = F.count("arrival_delay_min")

    return (
        ride_stops.groupBy("service_date", "line_ref", "operator_ref", "stop_key")
        .agg(
            F.count("*").cast("int").alias("planned_stops"),
            F.sum(F.col("is_observed").cast("int")).cast("int").alias("observed_stops"),
            valid_delay_count.cast("int").alias("valid_delay_stops"),
            F.round(F.avg("arrival_delay_min"), 1).alias("avg_delay_min"),
            F.round(F.percentile_approx("arrival_delay_min", P90_QUANTILE, 1000), 1).alias(
                "p90_delay_min"
            ),
            F.when(
                valid_delay_count > 0, F.round(100.0 * F.sum(on_time) / valid_delay_count, 2)
            ).alias("on_time_pct"),
            F.when(
                valid_delay_count > 0, F.round(100.0 * F.sum(late_5m) / valid_delay_count, 2)
            ).alias("late_5m_pct"),
        )
        .select(
            *_dwh_keys(),
            "stop_key",
            "planned_stops",
            "observed_stops",
            "valid_delay_stops",
            "avg_delay_min",
            "p90_delay_min",
            "on_time_pct",
            "late_5m_pct",
        )
    )


# ---------------------------------------------------------------- streaming

BUS_EVENT_SCHEMA = (
    "event_id string, timestamp string, operator_id int, line_ref int, "
    "operator_name string, line_number string, route_name string, vehicle_id string, "
    "velocity_kmh double, traffic_status string, location struct<lat:double, lon:double>"
)


def parse_bus_events(kafka_df: DataFrame) -> DataFrame:
    """Parse binary Kafka `value` JSON into typed bus events; drop malformed rows.

    Malformed records are already routed to the Dead Letter Queue by `es_consumer.py`.
    """
    return (
        kafka_df.select(F.from_json(F.col("value").cast("string"), BUS_EVENT_SCHEMA).alias("event"))
        .select("event.*")
        .withColumn("ts", F.to_timestamp("timestamp"))
        .where(
            F.col("event_id").isNotNull()
            & (F.trim(F.col("event_id")) != "")
            & F.col("ts").isNotNull()
            & F.col("line_ref").isNotNull()
        )
    )


def line_speed_windows(
    events: DataFrame, window: str = "5 minutes", watermark: str = DEFAULT_WATERMARK
) -> DataFrame:
    """Deduplicate GPS pings by `event_id` and aggregate per bus line and tumbling window.

    Deduplication uses `dropDuplicatesWithinWatermark` on streaming DataFrames (keeping the
    first report seen per `event_id` within the lateness window) and `dropDuplicates` on batch
    DataFrames. Grouping uses only the stable `(w, line_ref)` key so route metadata updates
    cannot produce competing documents for the same Elasticsearch window ID.
    """
    if events.isStreaming:
        if "spark.watermarkDelayMs" not in events.schema["ts"].metadata:
            events = events.withWatermark("ts", watermark)
        deduped = events.dropDuplicatesWithinWatermark(["event_id"])
    else:
        deduped = events.dropDuplicates(["event_id"])

    speed, stopped_flag = _speed_metrics()
    label_order = F.struct("ts", "event_id")

    return deduped.groupBy(F.window("ts", window).alias("w"), "line_ref").agg(
        F.max_by("line_number", label_order).alias("line_number"),
        F.max_by("operator_name", label_order).alias("operator_name"),
        F.count("*").alias("pings"),
        F.round(F.avg(speed), 1).alias("avg_speed_kmh"),
        F.round(100.0 * F.avg(stopped_flag), 1).alias("stopped_pct"),
        F.avg("location.lat").alias("lat"),
        F.avg("location.lon").alias("lon"),
    )
