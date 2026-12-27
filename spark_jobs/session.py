"""Shared SparkSession factory used by both the batch ETL and streaming jobs.

All cluster and storage endpoints are read from environment variables (configured in
`docker-compose.yml`), so the exact same code runs on the standalone Spark cluster
(`SPARK_MASTER=spark://spark-master:7077`) or locally during tests (`local[*]`).
Connector JARs (MongoDB, Postgres JDBC, S3A, Kafka) are baked into `docker/Dockerfile.spark`.
"""

from __future__ import annotations

import os

from pyspark.sql import SparkSession


def env(name: str, default: str) -> str:
    """Read an environment variable, falling back to `default` when unset."""
    return os.environ.get(name, default)


def build_session(app_name: str) -> SparkSession:
    """Create (or reuse) a SparkSession configured for MongoDB, MinIO (S3A), and UTC time."""
    builder = (
        SparkSession.builder.appName(app_name)
        .master(env("SPARK_MASTER", "local[*]"))
        # Store and parse all timestamps in UTC so daylight-saving shifts never corrupt joins;
        # convert to Israel local time only when computing local-hour display columns.
        .config("spark.sql.session.timeZone", "UTC")
        # Dynamic partition overwrite replaces only the service_date partition written by this
        # run instead of wiping every historical day already stored in the Parquet table.
        .config("spark.sql.sources.partitionOverwriteMode", "dynamic")
        .config("spark.sql.shuffle.partitions", env("SPARK_SHUFFLE_PARTITIONS", "8"))
        .config("spark.cores.max", env("SPARK_CORES_MAX", "1"))
        .config("spark.executor.memory", env("SPARK_EXECUTOR_MEMORY", "1g"))
        # MongoDB Bronze (raw) zone connection
        .config("spark.mongodb.read.connection.uri", env("MONGO_URI", "mongodb://localhost"))
        # MinIO data lake connection over the S3A connector
        .config("spark.hadoop.fs.s3a.endpoint", env("S3_ENDPOINT", "http://minio:9000"))
        .config("spark.hadoop.fs.s3a.access.key", env("S3_ACCESS_KEY", "minioadmin"))
        .config("spark.hadoop.fs.s3a.secret.key", env("S3_SECRET_KEY", "minioadmin"))
        .config("spark.hadoop.fs.s3a.path.style.access", "true")
        .config("spark.hadoop.fs.s3a.connection.ssl.enabled", "false")
        .config("spark.hadoop.fs.s3a.impl", "org.apache.hadoop.fs.s3a.S3AFileSystem")
    )
    # Executors on worker containers connect back to the driver; inside Docker the driver
    # must advertise its Docker service name (`SPARK_DRIVER_HOST`), not its container ID.
    driver_host = os.environ.get("SPARK_DRIVER_HOST")
    if driver_host:
        builder = builder.config("spark.driver.host", driver_host).config(
            "spark.driver.bindAddress", "0.0.0.0"
        )
    return builder.getOrCreate()
