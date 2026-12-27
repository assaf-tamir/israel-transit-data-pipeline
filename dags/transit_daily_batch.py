"""Daily transit batch DAG: planned vs. actual rides of the busiest bus lines.

    load_pings ──▶ extract_plan_actual ──▶ spark_batch_etl ──▶ data_quality

    1. load_pings           Landing NDJSON (from the Kafka stream) -> Mongo raw.vehicle_pings
    2. extract_plan_actual  OpenBus GTFS/SIRI rides, stops & routes -> Mongo raw zone
    3. spark_batch_etl      Mongo -> MinIO Parquet (silver/gold) + Postgres star schema
    4. data_quality         8 reconciliation and sanity checks on the warehouse

Runs at 07:00 Israel time for the service day that just ended (`ds`), after the ~04:00
night tail and OpenBus Stride's overnight GTFS-SIRI matching job finish. To process another
day (e.g. a historical backfill), trigger with config `{"service_date": "YYYY-MM-DD"}`.
Every task is idempotent, so retries and re-runs of a day are safe.
"""

from __future__ import annotations

from datetime import timedelta

import pendulum
from airflow import DAG
from airflow.models.param import Param
from airflow.operators.bash import BashOperator

PROJECT = "/opt/airflow/project"
# Jinja template evaluated by Airflow at runtime: use the manual param if provided, else `ds`.
SERVICE_DATE = "{{ params.service_date or ds }}"


def step(task_id: str, command: str, **kwargs) -> BashOperator:  # type: ignore[no-untyped-def]
    """Build a BashOperator that runs a project command for the current service date."""
    return BashOperator(
        task_id=task_id,
        bash_command=f"cd {PROJECT} && {command} --date {SERVICE_DATE}",
        **kwargs,
    )


with DAG(
    dag_id="transit_daily_batch",
    description="OpenBus plan vs. actual -> Mongo -> Spark -> MinIO + Postgres star schema",
    # Cron expression: run once a day at 07:00 Israel time.
    schedule="0 7 * * *",
    start_date=pendulum.datetime(2026, 12, 1, tz="Asia/Jerusalem"),
    # Do not auto-backfill every missed day since start_date when the DAG is first unpaused.
    catchup=False,
    # Run only one DAG execution at a time so runs do not collide on staging tables or Spark.
    max_active_runs=1,
    params={
        "service_date": Param(
            "",
            type="string",
            description="Override the service date (YYYY-MM-DD); empty = the scheduled day",
        )
    },
    default_args={
        "owner": "transit-pipeline",
        "retries": 2,
        "retry_delay": timedelta(minutes=3),
        "execution_timeout": timedelta(minutes=45),
    },
    tags=["transit", "batch", "spark"],
    doc_md=__doc__,
) as dag:
    load_pings = step("load_pings", "python -m batch.cli load-pings")

    # Airflow pool of size 1 ensures only one task hits the rate-limited OpenBus API at a time.
    extract = step("extract_plan_actual", "python -m batch.cli extract", pool="openbus_api")

    # spark_batch_etl gates its PostgreSQL commit transactionally with the critical
    # quality checks (rolling back on violation so readers keep the previous valid day),
    # and data_quality then audits the committed warehouse state explicitly.
    spark_etl = step(
        "spark_batch_etl",
        "python -m spark_jobs.batch_etl",
        execution_timeout=timedelta(minutes=30),
    )

    # retries=0: re-running SQL checks on the same bad warehouse data will not fix it;
    # fail immediately so the issue is visible in Airflow.
    quality = step("data_quality", "python -m batch.cli check", retries=0)

    load_pings >> extract >> spark_etl >> quality
