"""PostgreSQL checks shared by the Spark merge and the Airflow audit."""

CHECKS: list[tuple[str, str]] = [
    (
        "fact_ride has rows for the day",
        "SELECT CASE WHEN count(*) = 0 THEN 1 ELSE 0 END "
        "FROM dwh.fact_ride WHERE date_key = %(dk)s",
    ),
    (
        "agg_line_daily has rows for the day",
        "SELECT CASE WHEN count(*) = 0 THEN 1 ELSE 0 END "
        "FROM dwh.agg_line_daily WHERE date_key = %(dk)s",
    ),
    (
        "agg planned/executed match fact_ride per line",
        """
        SELECT count(*) FROM dwh.agg_line_daily a
        FULL JOIN (
            SELECT line_key, count(*) AS planned, count(*) FILTER (WHERE is_executed) AS executed
            FROM dwh.fact_ride WHERE date_key = %(dk)s GROUP BY line_key
        ) f ON f.line_key = a.line_key AND a.date_key = %(dk)s
        WHERE (a.date_key = %(dk)s OR a.date_key IS NULL)
          AND (a.planned_rides IS DISTINCT FROM f.planned
               OR a.executed_rides IS DISTINCT FROM f.executed)
        """,
    ),
    (
        "executed rides have a SIRI ride and a plausible duration",
        """
        SELECT count(*) FROM dwh.fact_ride
        WHERE date_key = %(dk)s AND is_executed
          AND (siri_ride_id IS NULL
               OR actual_duration_min IS NOT NULL AND actual_duration_min NOT BETWEEN 0 AND 600)
        """,
    ),
    (
        "planned rides start on the service day (local time, incl. night tail)",
        """
        SELECT count(*) FROM dwh.fact_ride f JOIN dwh.dim_date d USING (date_key)
        WHERE f.date_key = %(dk)s
          AND (f.planned_start AT TIME ZONE 'Asia/Jerusalem')::date
              NOT BETWEEN d.full_date AND d.full_date + 1
        """,
    ),
    (
        "agg_stop_daily counts match fact_ride_stop",
        """
        SELECT count(*) FROM dwh.agg_stop_daily a
        FULL JOIN (
            SELECT line_key, stop_key,
                   count(*) AS planned,
                   count(*) FILTER (WHERE is_observed) AS observed,
                   count(arrival_delay_min) AS valid_delays
            FROM dwh.fact_ride_stop WHERE date_key = %(dk)s
            GROUP BY line_key, stop_key
        ) f ON f.line_key = a.line_key AND f.stop_key = a.stop_key AND a.date_key = %(dk)s
        WHERE (a.date_key = %(dk)s OR a.date_key IS NULL)
          AND (a.planned_stops IS DISTINCT FROM f.planned
               OR a.observed_stops IS DISTINCT FROM f.observed
               OR a.valid_delay_stops IS DISTINCT FROM f.valid_delays)
        """,
    ),
    (
        "stop arrival delays within plausible bounds",
        """
        SELECT count(*) FROM dwh.fact_ride_stop
        WHERE date_key = %(dk)s
          AND arrival_delay_min IS NOT NULL
          AND arrival_delay_min NOT BETWEEN -30 AND 120
        """,
    ),
    (
        "observed ride stops within GPS distance threshold",
        """
        SELECT count(*) FROM dwh.fact_ride_stop
        WHERE date_key = %(dk)s AND is_observed
          AND (actual_arrival IS NULL OR gps_distance_m > 200)
        """,
    ),
]
