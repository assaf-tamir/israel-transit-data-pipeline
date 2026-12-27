"""Open-Meteo hourly precipitation ingestion (archive and forecast).

Fetches hourly precipitation for configured pilot sites, saves raw snapshots in MongoDB
(`weather_snapshots`), and upserts normalized UTC hourly rows into PostgreSQL (`dwh.weather_hour`).

Example usage:
    python -m batch.weather archive --from 2026-12-13 --to 2026-12-20 --site tlv-azrieli-v1
    python -m batch.weather forecast --site tlv-azrieli-v1 --days 3
"""

from __future__ import annotations

import argparse
import logging
import math
from contextlib import ExitStack, closing
from datetime import date, datetime, timedelta, timezone

import psycopg2
from pymongo import MongoClient

from batch import raw_zone
from common import config
from common.http import http_session

log = logging.getLogger("batch.weather")

PROVIDER = "open-meteo"
ARCHIVE_URL = "https://archive-api.open-meteo.com/v1/archive"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
WEATHER_COLLECTION = "weather_snapshots"
PAYLOAD_VERSION = 1
DEFAULT_TIMEOUT = 30
DEFAULT_FORECAST_DAYS = 3
DEFAULT_FORECAST_MAX_AGE_MINUTES = 120

PILOT_SITES = {
    "tlv-azrieli-v1": {
        "site_key": "tlv-azrieli-v1",
        "stop_key": 21472,
        "latitude": 32.074584,
        "longitude": 34.790607,
    },
}

_SAFE_PARAM_KEYS = (
    "latitude",
    "longitude",
    "start_date",
    "end_date",
    "forecast_days",
    "hourly",
    "timezone",
    "timeformat",
)

UPSERT_SITE_SQL = """
INSERT INTO dwh.weather_site (site_key, latitude, longitude)
VALUES (%s, %s, %s)
ON CONFLICT (site_key) DO UPDATE
SET latitude = EXCLUDED.latitude,
    longitude = EXCLUDED.longitude
"""

UPSERT_STOP_SITE_SQL = """
INSERT INTO dwh.stop_weather_site (stop_key, site_key)
SELECT s.stop_key, %s
FROM dwh.dim_stop s
WHERE s.stop_key = %s
ON CONFLICT (stop_key) DO UPDATE
SET site_key = EXCLUDED.site_key
"""

UPSERT_WEATHER_HOUR_SQL = """
INSERT INTO dwh.weather_hour (
    site_key,
    hour_start_utc,
    source_kind,
    fetched_at,
    model_run_at,
    precipitation_mm,
    probability_pct,
    raw_id
)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
ON CONFLICT (site_key, source_kind, hour_start_utc, fetched_at) DO UPDATE
SET model_run_at = EXCLUDED.model_run_at,
    precipitation_mm = EXCLUDED.precipitation_mm,
    probability_pct = EXCLUDED.probability_pct,
    raw_id = EXCLUDED.raw_id
"""

AS_OF_FORECAST_SQL = """
WITH request AS (
    SELECT %s::integer AS stop_key, %s::timestamptz AS target_hour,
           %s::timestamptz AS decision_at, %s::integer AS max_age_minutes
)
SELECT h.precipitation_mm, h.probability_pct, h.fetched_at, h.model_run_at
FROM request q
JOIN dwh.stop_weather_site m ON m.stop_key = q.stop_key
JOIN dwh.weather_hour h ON h.site_key = m.site_key
WHERE h.source_kind = 'forecast' AND h.hour_start_utc = q.target_hour
  AND h.fetched_at <= q.decision_at
  AND h.fetched_at >= q.decision_at - make_interval(mins => q.max_age_minutes)
  AND (h.model_run_at IS NULL OR h.model_run_at <= q.decision_at)
ORDER BY h.fetched_at DESC
LIMIT 1;
"""


def get_site(site_key: str) -> dict:
    """Return site config from PILOT_SITES or raise ValueError if unknown."""
    if site_key not in PILOT_SITES:
        known = ", ".join(sorted(PILOT_SITES))
        raise ValueError(f"Unknown weather site {site_key!r}; expected one of: {known}")
    return dict(PILOT_SITES[site_key])


def archive_params(site: dict, start_date: date, end_date: date) -> dict:
    """Build Open-Meteo archive query params padded -1 day / +2 days for UTC and night service."""
    if end_date < start_date:
        raise ValueError(f"end_date ({end_date}) must be on or after start_date ({start_date})")
    query_start = start_date - timedelta(days=1)
    query_end = end_date + timedelta(days=2)
    return {
        "latitude": site["latitude"],
        "longitude": site["longitude"],
        "start_date": query_start.isoformat(),
        "end_date": query_end.isoformat(),
        "hourly": "precipitation",
        "timezone": "GMT",
        "timeformat": "unixtime",
    }


def forecast_params(site: dict, forecast_days: int = DEFAULT_FORECAST_DAYS) -> dict:
    """Build Open-Meteo forecast query params for hourly precipitation and probability."""
    if not 1 <= forecast_days <= 16:
        raise ValueError(f"forecast_days must be between 1 and 16, got {forecast_days}")
    return {
        "latitude": site["latitude"],
        "longitude": site["longitude"],
        "hourly": "precipitation,precipitation_probability",
        "timezone": "GMT",
        "timeformat": "unixtime",
        "forecast_days": forecast_days,
    }


def _get_json(session, url: str, params: dict, timeout: int) -> dict:
    """Send a bounded GET request and validate that Open-Meteo returned a non-error JSON object."""
    response = session.get(url, params=params, timeout=timeout)
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, dict):
        raise ValueError(f"Open-Meteo returned {type(payload).__name__}, expected JSON object")
    if payload.get("error"):
        reason = payload.get("reason") or "unknown error"
        raise ValueError(f"Open-Meteo error: {reason}")
    return payload


def fetch_archive(
    session,
    site: dict,
    start_date: date,
    end_date: date,
    timeout: int = DEFAULT_TIMEOUT,
) -> dict:
    """Fetch hourly archive precipitation from Open-Meteo for `site` over padded date bounds."""
    params = archive_params(site, start_date, end_date)
    return _get_json(session, ARCHIVE_URL, params, timeout=timeout)


def fetch_forecast(
    session,
    site: dict,
    forecast_days: int = DEFAULT_FORECAST_DAYS,
    timeout: int = DEFAULT_TIMEOUT,
) -> dict:
    """Fetch hourly forecast precipitation and probability from Open-Meteo for `site`."""
    params = forecast_params(site, forecast_days=forecast_days)
    return _get_json(session, FORECAST_URL, params, timeout=timeout)


def _to_utc(value: datetime | str, label: str) -> datetime:
    """Convert an aware datetime (or ISO string) to UTC; reject naive timestamps."""
    dt = datetime.fromisoformat(value) if isinstance(value, str) else value
    if not isinstance(dt, datetime) or dt.tzinfo is None:
        raise ValueError(f"{label} must be a timezone-aware datetime")
    return dt.astimezone(timezone.utc)


def _check_precipitation(value) -> float | None:
    """Validate precipitation in mm while preserving None (never coerce missing to 0.0)."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Invalid precipitation value: {value!r}")
    amount = float(value)
    if not math.isfinite(amount) or amount < 0:
        raise ValueError(f"Precipitation must be finite and >= 0, got {value!r}")
    return amount


def _check_probability(value) -> int | None:
    """Validate precipitation probability percentage (0..100) while preserving None."""
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Invalid probability value: {value!r}")
    if not math.isfinite(value) or value < 0 or value > 100:
        raise ValueError(f"Probability must be between 0 and 100, got {value!r}")
    if float(value) != int(value):
        raise ValueError(f"Probability must be a whole percentage, got {value!r}")
    return int(value)


def parse_hourly_payload(
    payload: dict,
    *,
    site_key: str,
    source_kind: str,
    fetched_at: datetime,
    raw_id: str,
    model_run_at: datetime | None = None,
) -> list[dict]:
    """Validate an Open-Meteo hourly payload and normalize rows for `dwh.weather_hour`.

    Open-Meteo stamps hourly precipitation with the end of the hour, so each stored
    `hour_start_utc` shifts the returned timestamp back by one hour.
    """
    if source_kind not in ("archive", "forecast"):
        raise ValueError(f"source_kind must be 'archive' or 'forecast', got {source_kind!r}")
    if not isinstance(payload, dict):
        raise ValueError("Weather payload must be a dict")

    utc_offset = payload.get("utc_offset_seconds", 0)
    if utc_offset != 0:
        raise ValueError(f"Expected UTC payload (utc_offset_seconds=0), got {utc_offset!r}")

    fetched_utc = _to_utc(fetched_at, "fetched_at")
    model_run_utc = _to_utc(model_run_at, "model_run_at") if model_run_at is not None else None

    units = payload.get("hourly_units")
    hourly = payload.get("hourly")
    if not isinstance(units, dict) or not isinstance(hourly, dict):
        raise ValueError("Weather payload must contain 'hourly_units' and 'hourly' objects")

    if units.get("time") != "unixtime":
        raise ValueError(f"Expected hourly_units.time == 'unixtime', got {units.get('time')!r}")
    if units.get("precipitation") != "mm":
        raise ValueError(
            f"Expected hourly_units.precipitation == 'mm', got {units.get('precipitation')!r}"
        )
    if source_kind == "forecast" and units.get("precipitation_probability") != "%":
        raise ValueError(
            "Expected hourly_units.precipitation_probability == '%', "
            f"got {units.get('precipitation_probability')!r}"
        )

    times = hourly.get("time")
    precip = hourly.get("precipitation")
    probs = hourly.get("precipitation_probability")

    if not isinstance(times, list) or not times:
        raise ValueError("hourly.time must be a non-empty list")
    if not isinstance(precip, list) or len(precip) != len(times):
        raise ValueError("hourly.precipitation must be a list matching hourly.time length")

    if source_kind == "forecast":
        if not isinstance(probs, list) or len(probs) != len(times):
            raise ValueError(
                "hourly.precipitation_probability must be a list matching hourly.time length"
            )
    elif probs is not None and (not isinstance(probs, list) or len(probs) != len(times)):
        raise ValueError("hourly.precipitation_probability length must match hourly.time")

    rows = []
    prev_ts = None
    for idx, ts in enumerate(times):
        if isinstance(ts, bool) or not isinstance(ts, int):
            raise ValueError(f"Invalid unix timestamp at index {idx}: {ts!r}")
        if ts % 3600 != 0:
            raise ValueError(f"Timestamp at index {idx} is not on an hour boundary: {ts}")
        if prev_ts is not None and ts - prev_ts != 3600:
            raise ValueError(
                f"Timestamps must increase by 3600s; got {ts - prev_ts}s at index {idx}"
            )
        prev_ts = ts

        hour_start_utc = datetime.fromtimestamp(ts, tz=timezone.utc) - timedelta(hours=1)
        precip_mm = _check_precipitation(precip[idx])
        prob_pct = _check_probability(probs[idx]) if probs is not None else None

        rows.append(
            {
                "site_key": site_key,
                "hour_start_utc": hour_start_utc,
                "source_kind": source_kind,
                "fetched_at": fetched_utc,
                "model_run_at": model_run_utc,
                "precipitation_mm": precip_mm,
                "probability_pct": prob_pct,
                "raw_id": raw_id,
            }
        )

    return rows


def snapshot_interval(source_kind: str, params: dict) -> str:
    """Return a stable interval label for a raw snapshot ID."""
    if source_kind == "archive":
        return f"{params['start_date']}..{params['end_date']}"
    return f"days={params.get('forecast_days', DEFAULT_FORECAST_DAYS)}"


def snapshot_id(site_key: str, source_kind: str, params: dict, run_id: str) -> str:
    """Return a deterministic Mongo `_id` keyed by provider, site, source, interval, and run."""
    interval = snapshot_interval(source_kind, params)
    return f"{PROVIDER}:{site_key}:{source_kind}:{interval}:{run_id}"


def build_snapshot_doc(
    site_key: str,
    source_kind: str,
    params: dict,
    payload: dict,
    fetched_at: datetime,
    run_id: str,
) -> dict:
    """Build a raw MongoDB snapshot document for `weather_snapshots`."""
    fetched_utc = _to_utc(fetched_at, "fetched_at")
    interval = snapshot_interval(source_kind, params)
    sanitized_params = {k: params[k] for k in _SAFE_PARAM_KEYS if k in params}
    return {
        "_id": snapshot_id(site_key, source_kind, params, run_id),
        "provider": PROVIDER,
        "site_key": site_key,
        "source_kind": source_kind,
        "interval": interval,
        "run_id": run_id,
        "payload_version": PAYLOAD_VERSION,
        "fetched_at": fetched_utc.isoformat(),
        "requested_coords": {
            "latitude": params.get("latitude"),
            "longitude": params.get("longitude"),
        },
        "returned_coords": {
            "latitude": payload.get("latitude"),
            "longitude": payload.get("longitude"),
        },
        "params": sanitized_params,
        "response": payload,
    }


def upsert_weather_hours(conn, site: dict, rows: list[dict]) -> int:
    """Upsert site metadata, stop mapping (if stop exists), and hourly rows in one transaction."""
    with conn, conn.cursor() as cur:
        cur.execute(
            UPSERT_SITE_SQL,
            (site["site_key"], site["latitude"], site["longitude"]),
        )
        stop_key = site.get("stop_key")
        if stop_key is not None:
            cur.execute(UPSERT_STOP_SITE_SQL, (site["site_key"], stop_key))
            if cur.rowcount == 0:
                log.warning(
                    "Stop %s not yet in dwh.dim_stop; skipped dwh.stop_weather_site seed",
                    stop_key,
                )

        if rows:
            values = [
                (
                    row["site_key"],
                    row["hour_start_utc"],
                    row["source_kind"],
                    row["fetched_at"],
                    row["model_run_at"],
                    row["precipitation_mm"],
                    row["probability_pct"],
                    row["raw_id"],
                )
                for row in rows
            ]
            cur.executemany(UPSERT_WEATHER_HOUR_SQL, values)

    return len(rows)


def select_as_of_forecast(
    rows: list[dict],
    decision_at: datetime,
    max_age_minutes: int = DEFAULT_FORECAST_MAX_AGE_MINUTES,
    *,
    target_hour: datetime | None = None,
) -> dict | None:
    """Pick the latest fresh forecast available at `decision_at` without lookahead leakage.

    Matches `AS_OF_FORECAST_SQL`: requires `fetched_at <= decision_at`,
    `fetched_at >= decision_at - max_age_minutes`, and `model_run_at <= decision_at` (if set).
    """
    if max_age_minutes < 0:
        raise ValueError(f"max_age_minutes must be >= 0, got {max_age_minutes}")
    decision_utc = _to_utc(decision_at, "decision_at")
    earliest_utc = decision_utc - timedelta(minutes=max_age_minutes)
    target_utc = _to_utc(target_hour, "target_hour") if target_hour is not None else None

    eligible = []
    for row in rows:
        if "source_kind" in row and row["source_kind"] != "forecast":
            continue
        if target_utc is not None:
            row_hour = _to_utc(row["hour_start_utc"], "hour_start_utc")
            if row_hour != target_utc:
                continue
        fetched_utc = _to_utc(row["fetched_at"], "fetched_at")
        if fetched_utc > decision_utc or fetched_utc < earliest_utc:
            continue
        model_run = row.get("model_run_at")
        if model_run is not None and _to_utc(model_run, "model_run_at") > decision_utc:
            continue
        eligible.append((fetched_utc, row))

    if not eligible:
        return None
    _, chosen = max(eligible, key=lambda item: item[0])
    return chosen


def _ingest(
    *,
    site: dict,
    source_kind: str,
    params: dict,
    fetch_fn,
    collection,
    conn,
    run_id: str,
    now_utc: datetime | None = None,
) -> dict:
    """Run one idempotent weather fetch -> Mongo snapshot -> Postgres upsert."""
    doc_id = snapshot_id(site["site_key"], source_kind, params, run_id)
    existing = collection.find_one({"_id": doc_id})

    if existing is not None:
        reused = True
        fetched_at = _to_utc(existing["fetched_at"], "existing.fetched_at")
        payload = existing["response"]
        rows = parse_hourly_payload(
            payload,
            site_key=site["site_key"],
            source_kind=source_kind,
            fetched_at=fetched_at,
            raw_id=doc_id,
        )
    else:
        reused = False
        payload = fetch_fn()
        # Replay must never treat data as available before the HTTP request finished.
        fetched_at = _to_utc(now_utc or datetime.now(timezone.utc), "now_utc")
        rows = parse_hourly_payload(
            payload,
            site_key=site["site_key"],
            source_kind=source_kind,
            fetched_at=fetched_at,
            raw_id=doc_id,
        )
        doc = build_snapshot_doc(site["site_key"], source_kind, params, payload, fetched_at, run_id)
        raw_zone.upsert_many(collection, [doc])

    upserted = upsert_weather_hours(conn, site, rows)
    missing_precip = sum(1 for row in rows if row["precipitation_mm"] is None)
    log.info(
        "Weather %s site=%s run_id=%s interval=%s rows=%d "
        "missing_precip=%d reused=%s fetched_at=%s",
        source_kind,
        site["site_key"],
        run_id,
        snapshot_interval(source_kind, params),
        upserted,
        missing_precip,
        reused,
        fetched_at.isoformat(),
    )
    return {
        "raw_id": doc_id,
        "rows": upserted,
        "missing_precip": missing_precip,
        "reused": reused,
        "fetched_at": fetched_at,
    }


def ingest_archive(
    site_key: str,
    start_date: date,
    end_date: date,
    *,
    run_id: str | None = None,
    session=None,
    collection=None,
    conn=None,
    now_utc: datetime | None = None,
) -> dict:
    """Ingest hourly archive precipitation for `site_key` and `[start_date, end_date]`."""
    site = get_site(site_key)
    params = archive_params(site, start_date, end_date)
    effective_run_id = run_id or (now_utc or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")

    def run_with(active_session, active_collection, active_conn) -> dict:
        return _ingest(
            site=site,
            source_kind="archive",
            params=params,
            fetch_fn=lambda: fetch_archive(active_session, site, start_date, end_date),
            collection=active_collection,
            conn=active_conn,
            run_id=effective_run_id,
            now_utc=now_utc,
        )

    return _with_resources(session, collection, conn, run_with)


def ingest_forecast(
    site_key: str,
    *,
    forecast_days: int = DEFAULT_FORECAST_DAYS,
    run_id: str | None = None,
    session=None,
    collection=None,
    conn=None,
    now_utc: datetime | None = None,
) -> dict:
    """Ingest hourly forecast precipitation for `site_key`."""
    site = get_site(site_key)
    params = forecast_params(site, forecast_days=forecast_days)
    effective_run_id = run_id or (now_utc or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")

    def run_with(active_session, active_collection, active_conn) -> dict:
        return _ingest(
            site=site,
            source_kind="forecast",
            params=params,
            fetch_fn=lambda: fetch_forecast(active_session, site, forecast_days=forecast_days),
            collection=active_collection,
            conn=active_conn,
            run_id=effective_run_id,
            now_utc=now_utc,
        )

    return _with_resources(session, collection, conn, run_with)


def _with_resources(session, collection, conn, fn):
    """Open default HTTP, MongoDB, and Postgres clients when callers do not supply fakes."""
    with ExitStack() as stack:
        if session is None:
            session = stack.enter_context(closing(http_session()))
        if collection is None:
            mongo = stack.enter_context(closing(MongoClient(config.MONGO_URI)))
            collection = mongo[config.MONGO_RAW_DB][WEATHER_COLLECTION]
        if conn is None:
            conn = psycopg2.connect(
                host=config.DWH_HOST,
                port=config.DWH_PORT,
                dbname=config.DWH_DB,
                user=config.DWH_USER,
                password=config.DWH_PASSWORD,
            )
            stack.callback(conn.close)
        return fn(session, collection, conn)


def build_parser() -> argparse.ArgumentParser:
    """Build the CLI argument parser for archive and forecast weather commands."""
    parser = argparse.ArgumentParser(description="Ingest Open-Meteo hourly weather data.")
    subparsers = parser.add_subparsers(dest="command", required=True)

    archive_parser = subparsers.add_parser("archive", help="Ingest historical archive rainfall")
    archive_parser.add_argument(
        "--from", dest="date_from", type=date.fromisoformat, required=True, help="Start YYYY-MM-DD"
    )
    archive_parser.add_argument(
        "--to", dest="date_to", type=date.fromisoformat, required=True, help="End YYYY-MM-DD"
    )
    archive_parser.add_argument("--site", default="tlv-azrieli-v1", help="Pilot site key")
    archive_parser.add_argument("--run-id", default=None, help="Logical run ID for idempotency")

    forecast_parser = subparsers.add_parser("forecast", help="Ingest hourly rainfall forecast")
    forecast_parser.add_argument("--site", default="tlv-azrieli-v1", help="Pilot site key")
    forecast_parser.add_argument(
        "--days", type=int, default=DEFAULT_FORECAST_DAYS, help="Forecast horizon in days (1..16)"
    )
    forecast_parser.add_argument("--run-id", default=None, help="Logical run ID for idempotency")

    return parser


def main(argv: list[str] | None = None) -> None:
    """CLI entry point for `python -m batch.weather`."""
    logging.basicConfig(
        level=config.LOG_LEVEL,
        format="%(asctime)s %(levelname)-7s %(name)s | %(message)s",
    )
    args = build_parser().parse_args(argv)
    if args.command == "archive":
        ingest_archive(args.site, args.date_from, args.date_to, run_id=args.run_id)
    elif args.command == "forecast":
        ingest_forecast(args.site, forecast_days=args.days, run_id=args.run_id)


if __name__ == "__main__":
    main()
