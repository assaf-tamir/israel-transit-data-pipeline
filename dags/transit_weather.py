"""Airflow DAGs for Open-Meteo hourly weather ingestion.

Two independent schedules keep weather failures isolated from `transit_daily_batch`:
    1. `transit_weather_archive`   Daily at 04:15 UTC over the last 7 complete days.
    2. `transit_weather_forecast`  Hourly at :10 UTC for the next 3 days.

Both DAGs skip cleanly unless `WEATHER_ENABLED=true` is set in the Airflow environment.
No network or database calls execute at DAG import time.
"""

from __future__ import annotations

import os
from datetime import timedelta

import pendulum
from airflow import DAG
from airflow.models.param import Param
from airflow.operators.bash import BashOperator
from airflow.operators.python import ShortCircuitOperator

PROJECT = "/opt/airflow/project"
DEFAULT_SITE = "tlv-azrieli-v1"
START_DATE_UTC = pendulum.datetime(2026, 12, 1, tz="UTC")

DEFAULT_ARGS = {
    "owner": "transit-pipeline",
    "retries": 2,
    "retry_delay": timedelta(minutes=3),
    "execution_timeout": timedelta(minutes=10),
}


def weather_enabled() -> bool:
    """Return True only when optional weather ingestion is explicitly enabled."""
    return os.getenv("WEATHER_ENABLED", "false").lower() == "true"


with DAG(
    dag_id="transit_weather_archive",
    description="Open-Meteo archive precipitation -> Mongo snapshots + Postgres dwh.weather_hour",
    schedule="15 4 * * *",
    start_date=START_DATE_UTC,
    catchup=False,
    max_active_runs=1,
    params={
        "site": Param(
            DEFAULT_SITE,
            type="string",
            description="Pilot weather site key",
        ),
        "date_from": Param(
            "",
            type="string",
            description="Override archive start date (YYYY-MM-DD); empty = ds minus 6 days",
        ),
        "date_to": Param(
            "",
            type="string",
            description="Override archive end date (YYYY-MM-DD); empty = ds",
        ),
    },
    default_args=DEFAULT_ARGS,
    tags=["transit", "weather", "archive"],
    doc_md=__doc__,
) as archive_dag:
    archive_gate = ShortCircuitOperator(
        task_id="check_weather_enabled",
        python_callable=weather_enabled,
    )
    ingest_archive = BashOperator(
        task_id="ingest_weather_archive",
        bash_command=(
            f"cd {PROJECT} && python -m batch.weather archive "
            '--from "$DATE_FROM" --to "$DATE_TO" --site "$WEATHER_SITE" --run-id "$RUN_ID"'
        ),
        append_env=True,
        env={
            "DATE_FROM": "{{ params.date_from or macros.ds_add(ds, -6) }}",
            "DATE_TO": "{{ params.date_to or ds }}",
            "WEATHER_SITE": "{{ params.site }}",
            "RUN_ID": "{{ run_id }}",
        },
    )
    archive_gate >> ingest_archive


with DAG(
    dag_id="transit_weather_forecast",
    description="Open-Meteo forecast precipitation -> Mongo snapshots + Postgres dwh.weather_hour",
    schedule="10 * * * *",
    start_date=START_DATE_UTC,
    catchup=False,
    max_active_runs=1,
    params={
        "site": Param(
            DEFAULT_SITE,
            type="string",
            description="Pilot weather site key",
        ),
        "days": Param(
            3,
            type="integer",
            minimum=1,
            maximum=16,
            description="Forecast horizon in days (1..16)",
        ),
    },
    default_args=DEFAULT_ARGS,
    tags=["transit", "weather", "forecast"],
    doc_md=__doc__,
) as forecast_dag:
    forecast_gate = ShortCircuitOperator(
        task_id="check_weather_enabled",
        python_callable=weather_enabled,
    )
    ingest_forecast = BashOperator(
        task_id="ingest_weather_forecast",
        bash_command=(
            f"cd {PROJECT} && python -m batch.weather forecast "
            '--site "$WEATHER_SITE" --days "$FORECAST_DAYS" --run-id "$RUN_ID"'
        ),
        append_env=True,
        env={
            "WEATHER_SITE": "{{ params.site }}",
            "FORECAST_DAYS": "{{ params.days }}",
            "RUN_ID": "{{ run_id }}",
        },
    )
    forecast_gate >> ingest_forecast
