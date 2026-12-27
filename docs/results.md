# Results: one week of plan vs. actual (2026-12-13 → 2026-12-20)

Backfill of 8 service days with the `transit_daily_batch` DAG, after the review fixes in
PR #9. Every run passed all 8 data quality checks. Numbers come from `dwh.agg_line_daily`
and `dwh.agg_stop_daily` (read as `analyst_ro`).

**Scope.** The same 60 lines every day: the busiest lines by GPS pings on 2026-12-16. Friday
and Saturday run only 57 and 54 of them. Stop-level delays cover the 10 busiest of these lines.

## Daily summary

| Date | Day | Lines | Planned | Executed | Missed | Missed % | Duration Δ (min) | Stop coverage % | Stop delay (min) | On time % |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2026-12-13 | Sun | 60 | 4,269 | 4,151 | 118 | 2.76 | +14.2 | 31.0 | +8.2 | 36.6 |
| 2026-12-14 | Mon | 60 | 4,281 | 4,175 | 106 | 2.48 | +15.4 | 24.0 | +8.2 | 40.5 |
| 2026-12-15 | Tue | 60 | 4,273 | 4,157 | 116 | 2.71 | +15.7 | 34.1 | +8.9 | 38.8 |
| 2026-12-16 | Wed | 60 | 4,273 | 4,193 | 80 | 1.87 | +15.5 | **7.3** | *(excluded)* | — |
| 2026-12-17 | Thu | 60 | 4,259 | 4,084 | 175 | 4.11 | +15.4 | 37.9 | +8.5 | 37.9 |
| 2026-12-18 | Fri | 57 | 1,884 | 1,877 | 7 | 0.37 | +13.1 | 16.8 | +10.8 | 26.9 |
| 2026-12-19 | Sat | 54 | 825 | 815 | 10 | 1.21 | +6.4 | 29.9 | +8.2 | 41.0 |
| 2026-12-20 | Sun | 60 | 4,111 | 4,029 | 82 | 1.99 | +14.6 | 34.1 | +8.6 | 37.7 |

* **Duration Δ** is the actual minus planned ride duration, averaged with a weight per executed ride.
* **Stop delay** is the actual minus planned arrival at the stop, weighted by valid observations.
* **On time** means between −2 and +5 minutes of the planned arrival.
* **Stop coverage** is the share of planned stops for which OpenBus has a GPS point within 200 m.

## Weekdays vs. weekend

| | Days | Planned rides / day | Missed % | Duration Δ (min) | Stop delay (min) |
|---|---:|---:|---:|---:|---:|
| Weekdays (Sun–Thu) | 6 | 4,244 | 2.66 | +15.1 | +8.5 |
| Weekend (Fri–Sat) | 2 | 1,355 | 0.63 | +11.0 | +9.5 |

Both rows are weighted by volume, not averaged day by day.

## Findings

- **About 1 in 40 planned weekday rides never runs** (2.66%). Thursday 2026-12-17 was the worst day at 4.11%. Weekends have a quarter of the volume and almost no missed rides.
- **Rides take about 15 minutes longer than planned on weekdays** and about 6 minutes longer on Saturday, when traffic is light.
- **Buses reach a stop about 8.5 minutes late on average.** Only 37–41% of stop arrivals are on time. Friday is the least punctual day (26.9% on time).
- **Operators with the most missed rides** (only operators with more than 500 planned rides): Superbus 10.6% and United Tours 9.5%, against 2.6–4.7% for Electra Afikim, Dan and Metropoline.

## Screenshots

Multi-day trends. 2026-12-16 is left out of the stop-delay line because of its low coverage:

![Trends tab](images/results/trends.png)

Stop-level delays for 2026-12-20:

![Stop delays tab](images/results/stops.png)

Operators and worst lines for 2026-12-20:

![Operators tab](images/results/ops.png)

## Data caveats

- **Stop coverage is partial at the source.** OpenBus Stride fills the nearest GPS point for only part of the SIRI stops. On 2026-12-16 that was 3,382 of 32,090 stops, and the coverage stayed at 7.3% five days later. The dashboard therefore leaves out any day whose coverage is below half of the median day (`STOP_COVERAGE_MIN_RATIO`).
- **The latest day is still being filled.** In the 07:00 run on 2026-12-21, the stop delay for 2026-12-20 came out at −1.7 min. Re-run at 13:00, the same day gave +8.6 min at 34% coverage. Re-run the last day after 1–2 days.
- **Comparable days need the same lines.** Without `BATCH_LINE_REFS` each day analyses its own busiest lines, so weekday and weekend figures would compare different lines. `python -m batch.cli top-lines --date D` prints a fixed set.

## Route comparison pilot

Verified on 27 December 2026 with the local warehouse. The ordered pair from Azrieli Center (21472) to HaHagana station (20353) covers 13–20 December 2026, all service days, 08:00–08:59 in Israel. Only December 15 and 18 passed coverage for both lines. The API and Streamlit withheld the winner because at least four shared dates are needed.

| Line | Scheduled before filtering | Retained | Valid destination observations | Timed segments |
|---|---:|---:|---:|---:|
| 71 | 33 | 8 | 7 | 6 |
| 83 | 21 | 6 | 6 | 5 |

The [Open-Meteo](https://open-meteo.com/) pilot loaded 264 archive hours and 72 forecast hours for one site. A repeated archive run reused the original Mongo snapshot and retrieval timestamp. PostgreSQL retained one version per hour for that run. All 54 scheduled rides had matched weather. Both shared dates were dry at the selected hour, so the pilot cannot establish a wet-weather effect. Hourly precipitation was grouped as dry below 0.1 mm and wet otherwise, with missing amounts kept separate. Weather data is provided under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

**Synthetic examples.** The complete example ranks A first for consistency (86 against 80) and B first for typical time (11 against 14 minutes). The separate eight-Tuesday weather example gives A dry and wet P90 times of 18 and 23 minutes, and B 21 and 32 minutes. Each bar represents 20 valid segments over four dates. These examples check calculation and display behavior. They do not measure predictive improvement.

![Expo web preview of the synthetic reliability example in Hebrew](images/results/route-comparison-mobile.png)

![Synthetic wet and dry segment times in the sixth Streamlit tab](images/results/route-comparison.png)

The [setup instructions](../README.md#scenario-c-quick-start) cover the Expo and Python clients. The review used Python 3.10 locally and Python 3.12 for the locked API tests. The containers reported FastAPI 0.169.0 and Streamlit 1.69.0. Streamlit 1.65.0 was also tested locally. Expo SDK 52 exported Android, iOS and web bundles. The browser check used the web app at a 390-pixel viewport with local FastAPI and PostgreSQL. Native handset behavior remains unverified.

## Reproduce

```bash
docker compose --profile batch up -d
# Trigger transit_daily_batch in Airflow once per day with {"service_date": "2026-12-13"} … "2026-12-20"
docker compose --profile dashboard up -d dashboard   # http://localhost:8501
```

Plan and actual data come from the public OpenBus Stride API, so a fresh clone produces the
same ride-level numbers. Stop coverage can be higher than above, because OpenBus keeps
filling it in after the fact.
