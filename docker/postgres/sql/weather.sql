-- Additive migration for Open-Meteo hourly weather enrichment.
-- Safe to run multiple times on fresh or existing databases (preserves volumes).

SET ROLE etl_writer;

CREATE TABLE IF NOT EXISTS dwh.weather_site (
    site_key text PRIMARY KEY,
    latitude double precision NOT NULL CHECK (latitude BETWEEN -90 AND 90),
    longitude double precision NOT NULL CHECK (longitude BETWEEN -180 AND 180)
);

CREATE TABLE IF NOT EXISTS dwh.stop_weather_site (
    stop_key integer PRIMARY KEY REFERENCES dwh.dim_stop(stop_key),
    site_key text NOT NULL REFERENCES dwh.weather_site(site_key)
);

CREATE TABLE IF NOT EXISTS dwh.weather_hour (
    site_key text NOT NULL REFERENCES dwh.weather_site(site_key),
    hour_start_utc timestamptz NOT NULL,
    source_kind text NOT NULL CHECK (source_kind IN ('archive', 'forecast')),
    fetched_at timestamptz NOT NULL,
    model_run_at timestamptz,
    precipitation_mm numeric(7,2) CHECK (precipitation_mm >= 0),
    probability_pct smallint CHECK (probability_pct BETWEEN 0 AND 100),
    raw_id text NOT NULL,
    PRIMARY KEY (site_key, source_kind, hour_start_utc, fetched_at)
);

GRANT SELECT ON dwh.weather_site, dwh.stop_weather_site, dwh.weather_hour TO analyst_ro;

RESET ROLE;
