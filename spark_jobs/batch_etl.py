"""Daily Spark batch ETL: Bronze (MongoDB) -> Silver/Gold (MinIO) -> Star Schema (Postgres).

    Bronze (Mongo)                Silver (MinIO Parquet)                 Gold (MinIO + Postgres DWH)
    vehicle_pings   ──► silver_pings       s3a://lake/silver/vehicle_pings ─┐
    gtfs_rides   ─┐                                                         ├► agg_line_daily ─► dwh
    siri_rides   ─┴──► silver_rides        s3a://lake/silver/rides  ────────┼► fact_ride      ─► dwh
    gtfs_routes  ───────────────────────────────────────────────────────────┴► dim_line/operator
    gtfs_ride_stops ─┐
    siri_ride_stops ─┴► silver_ride_stops  s3a://lake/silver/ride_stops ────┬► dim_stop       ─► dwh
                                                                            ├► fact_ride_stop ─► dwh
                                                                            └► agg_stop_daily ─► dwh

Step-by-step execution:
    1. Read one service date from MongoDB (filtering pushed down with `$match`).
    2. Build clean Silver DataFrames and write Parquet partitions to MinIO (dynamic
       partition overwrite replaces only today's date partition).
    3. Write Gold dimensions, facts, and aggregates into Postgres `staging.*` tables.
    4. Merge `staging.*` into `dwh.*` inside one SQL transaction (upsert dimensions,
       delete + insert the day's facts) so re-runs are idempotent and failures roll back.

Usage:
    python -m spark_jobs.batch_etl --date 2026-12-15
"""

from __future__ import annotations

import argparse
import json
import logging
import os
from datetime import date

import psycopg2
from pyspark.sql import DataFrame, SparkSession
from pyspark.sql import functions as F

from spark_jobs import transforms as tf
from spark_jobs.session import build_session, env

log = logging.getLogger("batch_etl")

LAKE = env("LAKE_URI", "s3a://lake")
RAW_DB = env("MONGO_RAW_DB", "transit_raw")

# Explicit read schemas: MongoDB projects only these fields, and an empty day still
# yields a DataFrame with the expected columns instead of an inferred empty schema.
PINGS_SCHEMA = (
    "event_id string, timestamp string, service_date string, line_ref int, operator_id int, "
    "vehicle_id string, velocity_kmh double, traffic_status string, lat double, lon double"
)
PLANNED_SCHEMA = (
    "id long, service_date string, gtfs_route__line_ref int, gtfs_route__operator_ref int, "
    "start_time string, end_time string"
)
ACTUAL_SCHEMA = (
    "id long, gtfs_ride_id long, route_gtfs_ride_id long, "
    "vehicle_ref string, duration_minutes double, scheduled_start_time string"
)
ROUTES_SCHEMA = (
    "id long, date string, line_ref int, operator_ref int, agency_name string, "
    "route_short_name string, route_long_name string, route_mkt string, route_direction string"
)
PLANNED_STOPS_SCHEMA = (
    "id long, service_date string, gtfs_ride_id long, stop_sequence int, arrival_time string, "
    "gtfs_stop__code int, gtfs_stop__name string, gtfs_stop__city string, "
    "gtfs_stop__lat double, gtfs_stop__lon double"
)
ACTUAL_STOPS_SCHEMA = (
    "id long, siri_ride_id long, order int, "
    "nearest_siri_vehicle_location__recorded_at_time string, "
    "nearest_siri_vehicle_location__distance_from_siri_ride_stop_meters double"
)


def read_raw(spark: SparkSession, collection: str, day: date, schema: str) -> DataFrame:
    return (
        spark.read.format("mongodb")
        .option("database", RAW_DB)
        .option("collection", collection)
        .option("aggregation.pipeline", json.dumps([{"$match": {"service_date": day.isoformat()}}]))
        .schema(schema)
        .load()
    )


def write_lake(df: DataFrame, path: str, partitions: list[str]) -> None:
    df.write.mode("overwrite").partitionBy(*partitions).parquet(f"{LAKE}/{path}")
    log.info("Lake: wrote %s (partitioned by %s)", path, ", ".join(partitions))


def write_staging(df: DataFrame, table: str) -> None:
    url = (
        f"jdbc:postgresql://{env('DWH_HOST', 'postgres')}:"
        f"{env('DWH_PORT', '5432')}/{env('DWH_DB', 'transit_dwh')}"
    )
    (
        df.write.format("jdbc")
        .option("url", url)
        .option("dbtable", f"staging.{table}")
        .option("user", env("DWH_USER", "etl_writer"))
        .option("password", env("DWH_PASSWORD", ""))
        .option("driver", "org.postgresql.Driver")
        .mode("overwrite")
        .save()
    )


# Staging -> Single-Transaction Upsert/Replace pattern:
#   1. Upsert dimension rows (preserve real names over placeholders).
#   2. Delete any existing fact/aggregate rows for this service date.
#   3. Insert the freshly computed rows from staging.*.
# Everything runs inside one Postgres transaction so a failure leaves the DWH untouched.
MERGE_SQL = """
-- 1. Ensure the calendar row exists in dim_date.
INSERT INTO dwh.dim_date (date_key, full_date, day_of_week, day_name, is_weekend, month, year)
SELECT %(dk)s, d, extract(dow FROM d)::int + 1, trim(to_char(d, 'Day')),
       extract(dow FROM d) IN (5, 6), extract(month FROM d), extract(year FROM d)
FROM (SELECT %(day)s::date AS d) x
ON CONFLICT (date_key) DO NOTHING;

-- 2. Upsert dimensions (keep real names if a run only saw a placeholder).
INSERT INTO dwh.dim_operator (operator_key, operator_name)
SELECT operator_key, operator_name FROM staging.dim_operator
ON CONFLICT (operator_key) DO UPDATE
  SET operator_name = EXCLUDED.operator_name, updated_at = now()
  WHERE dwh.dim_operator.operator_name LIKE 'Operator %%'      -- never overwrite a real name
     OR EXCLUDED.operator_name NOT LIKE 'Operator %%';

INSERT INTO dwh.dim_line
    (line_key, operator_key, line_number, route_name, route_mkt, route_direction)
SELECT line_key, operator_key, line_number, route_name, route_mkt, route_direction
FROM staging.dim_line
ON CONFLICT (line_key) DO UPDATE
  SET operator_key = EXCLUDED.operator_key,
      line_number = EXCLUDED.line_number,
      route_name = coalesce(EXCLUDED.route_name, dwh.dim_line.route_name),
      route_mkt = coalesce(EXCLUDED.route_mkt, dwh.dim_line.route_mkt),
      route_direction = coalesce(EXCLUDED.route_direction, dwh.dim_line.route_direction),
      updated_at = now();

-- 3. Replace all fact and daily-aggregate rows for this service date (child tables first).
DELETE FROM dwh.agg_stop_daily WHERE date_key = %(dk)s;
DELETE FROM dwh.fact_ride_stop WHERE date_key = %(dk)s;
DELETE FROM dwh.agg_line_daily WHERE date_key = %(dk)s;
DELETE FROM dwh.fact_ride WHERE date_key = %(dk)s;

INSERT INTO dwh.fact_ride (gtfs_ride_id, date_key, line_key, operator_key, planned_start,
    planned_end, planned_duration_min, planned_start_hour, is_executed, siri_ride_id,
    vehicle_ref, actual_duration_min, duration_delta_min, duration_outlier)
SELECT gtfs_ride_id, date_key, line_key, operator_key, planned_start, planned_end,
       planned_duration_min, planned_start_hour, is_executed, siri_ride_id, vehicle_ref,
       actual_duration_min, duration_delta_min, duration_outlier
FROM staging.fact_ride
ON CONFLICT (gtfs_ride_id) DO UPDATE SET date_key = EXCLUDED.date_key;  -- ride ids are global

INSERT INTO dwh.agg_line_daily (date_key, line_key, operator_key, planned_rides, executed_rides,
    missed_rides, missed_pct, avg_duration_delta_min, gps_pings, avg_speed_kmh, stopped_pct)
SELECT date_key, line_key, operator_key, planned_rides, executed_rides, missed_rides,
       missed_pct, avg_duration_delta_min, gps_pings, avg_speed_kmh, stopped_pct
FROM staging.agg_line_daily;
"""

# Executed inside the same transaction as MERGE_SQL when stop-level data is available.
MERGE_STOPS_SQL = """
-- 4. Upsert stop dimension and insert stop-level facts and daily aggregates.
INSERT INTO dwh.dim_stop (stop_key, stop_name, city, lat, lon)
SELECT stop_key, stop_name, city, lat, lon FROM staging.dim_stop
ON CONFLICT (stop_key) DO UPDATE
  SET stop_name = EXCLUDED.stop_name,
      city = coalesce(EXCLUDED.city, dwh.dim_stop.city),
      lat = coalesce(EXCLUDED.lat, dwh.dim_stop.lat),
      lon = coalesce(EXCLUDED.lon, dwh.dim_stop.lon),
      updated_at = now();

INSERT INTO dwh.fact_ride_stop (gtfs_ride_stop_id, gtfs_ride_id, date_key, line_key,
    operator_key, stop_key, stop_sequence, planned_arrival, planned_arrival_hour,
    actual_arrival, gps_distance_m, arrival_delay_min, is_observed, delay_outlier)
SELECT gtfs_ride_stop_id, gtfs_ride_id, date_key, line_key, operator_key, stop_key,
       stop_sequence, planned_arrival, planned_arrival_hour, actual_arrival, gps_distance_m,
       arrival_delay_min, is_observed, delay_outlier
FROM staging.fact_ride_stop
ON CONFLICT (gtfs_ride_stop_id) DO UPDATE
  SET date_key = EXCLUDED.date_key,
      actual_arrival = EXCLUDED.actual_arrival,
      gps_distance_m = EXCLUDED.gps_distance_m,
      arrival_delay_min = EXCLUDED.arrival_delay_min,
      is_observed = EXCLUDED.is_observed,
      delay_outlier = EXCLUDED.delay_outlier,
      loaded_at = now();

INSERT INTO dwh.agg_stop_daily (date_key, line_key, operator_key, stop_key, planned_stops,
    observed_stops, valid_delay_stops, avg_delay_min, p90_delay_min, on_time_pct, late_5m_pct)
SELECT date_key, line_key, operator_key, stop_key, planned_stops, observed_stops,
       valid_delay_stops, avg_delay_min, p90_delay_min, on_time_pct, late_5m_pct
FROM staging.agg_stop_daily;
"""


def merge_into_dwh(day: date, *, has_stops: bool = False) -> None:
    """Promote `staging.*` into `dwh.*` inside one atomic Postgres transaction."""
    conn = psycopg2.connect(
        host=env("DWH_HOST", "postgres"),
        port=int(env("DWH_PORT", "5432")),
        dbname=env("DWH_DB", "transit_dwh"),
        user=env("DWH_USER", "etl_writer"),
        password=env("DWH_PASSWORD", ""),
    )
    params = {"dk": int(day.strftime("%Y%m%d")), "day": day.isoformat()}
    try:
        with conn, conn.cursor() as cursor:
            cursor.execute(MERGE_SQL, params)
            if has_stops:
                cursor.execute(MERGE_STOPS_SQL, params)
    finally:
        conn.close()
    log.info("DWH: merged service date %s (stops=%s)", day, has_stops)


def _run_rides_pipeline(spark: SparkSession, day: date) -> DataFrame:
    """Transform rides, routes, and GPS pings into Silver/Gold lake + staging tables."""
    # Rides that have not started yet (when today's partial day is processed) are
    # neither executed nor missed, so exclude them. Has no effect on a completed day.
    planned = read_raw(spark, "gtfs_rides", day, PLANNED_SCHEMA).where(
        F.to_timestamp("start_time") <= F.current_timestamp() - F.expr("INTERVAL 30 MINUTES")
    )
    if planned.isEmpty():
        raise SystemExit(f"No planned rides in the raw zone for {day}: run `extract` first.")

    actual = read_raw(spark, "siri_rides", day, ACTUAL_SCHEMA)
    routes = read_raw(spark, "gtfs_routes", day, ROUTES_SCHEMA)
    pings = tf.silver_pings(read_raw(spark, "vehicle_pings", day, PINGS_SCHEMA))

    # Cache `rides` because it is reused for counts, MinIO writes, Gold tables, and stop joins.
    rides = tf.silver_rides(planned, actual).cache()
    log.info(
        "Silver: %d planned rides, %d executed",
        rides.count(),
        rides.where("is_executed").count(),
    )

    write_lake(pings, "silver/vehicle_pings", ["service_date", "operator_ref"])
    write_lake(rides, "silver/rides", ["service_date"])

    agg_lines = tf.agg_line_daily(rides, pings)
    day_col = F.lit(day.isoformat()).cast("date")
    write_lake(
        agg_lines.withColumn("service_date", day_col),
        "gold/agg_line_daily",
        ["service_date"],
    )

    write_staging(tf.dim_operator(routes, rides), "dim_operator")
    write_staging(tf.dim_line(routes, rides), "dim_line")
    write_staging(tf.fact_ride(rides), "fact_ride")
    write_staging(agg_lines, "agg_line_daily")
    return rides


def _run_stops_pipeline(spark: SparkSession, day: date, rides: DataFrame) -> bool:
    """Transform stop-level arrival data into Silver/Gold lake + staging tables if present."""
    planned_stops = read_raw(spark, "gtfs_ride_stops", day, PLANNED_STOPS_SCHEMA)
    actual_stops = read_raw(spark, "siri_ride_stops", day, ACTUAL_STOPS_SCHEMA)
    ride_stops = tf.silver_ride_stops(planned_stops, actual_stops, rides).cache()

    if ride_stops.isEmpty():
        return False

    log.info(
        "Silver stops: %d planned stops, %d observed",
        ride_stops.count(),
        ride_stops.where("is_observed").count(),
    )
    write_lake(ride_stops, "silver/ride_stops", ["service_date"])

    agg_stops = tf.agg_stop_daily(ride_stops)
    day_col = F.lit(day.isoformat()).cast("date")
    write_lake(
        agg_stops.withColumn("service_date", day_col),
        "gold/agg_stop_daily",
        ["service_date"],
    )

    write_staging(tf.dim_stop(ride_stops), "dim_stop")
    write_staging(tf.fact_ride_stop(ride_stops), "fact_ride_stop")
    write_staging(agg_stops, "agg_stop_daily")
    return True


def run(day: date) -> None:
    """Run the full Bronze -> Silver -> Gold -> Postgres batch ETL for `day`."""
    spark = build_session(f"transit-batch-etl-{day}")
    try:
        rides = _run_rides_pipeline(spark, day)
        has_stops = _run_stops_pipeline(spark, day, rides)
        merge_into_dwh(day, has_stops=has_stops)
    finally:
        spark.stop()


def main() -> None:
    """Parse `--date` and run the Spark batch ETL job."""
    logging.basicConfig(
        level=os.environ.get("LOG_LEVEL", "INFO"),
        format="%(asctime)s %(levelname)-7s %(name)s | %(message)s",
    )
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", type=date.fromisoformat, required=True)
    run(parser.parse_args().date)


if __name__ == "__main__":
    main()
