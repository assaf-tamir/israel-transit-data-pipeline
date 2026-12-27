# Results: one week of plan vs. actual (2026-12-13 → 2026-12-20)

The [run manifest](run_manifest.json) reconstructs the eight-day backfill from the
[original report at 9be51c5](https://github.com/assaf-tamir/israel-transit-data-pipeline/blob/9be51c5778c720b4cd34c5fb10d3c8308e06bb65/docs/results.md).
That report records eight passing quality checks per day. The extraction timestamp
and execution revision were not recorded. The results below describe that historical run.

**Scope.** The same ordered set of 60 lines every day (`BATCH_LINE_REFS` in
[`run_manifest.json`](run_manifest.json)):
- line 143 in both directions (`43392`, `43393`, Superbus, Holon ↔ Petah Tikva), placed first
  so it is included in stop-level extraction (`BATCH_STOP_MAX_LINES=10`);
- the 58 busiest lines by GPS pings on `2026-12-16`.

On Friday and Saturday only 57 and 53 of these lines operate. Stop-level delays cover the
first 10 lines of the ordered set.

## Daily summary

| Date | Day | Lines | Planned | Matched | Unmatched planned trips | Unmatched % | Duration Δ (min) | Stop coverage % | Stop delay (min) | On time % |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 2026-12-13 | Sun | 60 | 4,303 | 4,181 | 122 | 2.84 | +14.6 | 26.9 | +8.2 | 36.0 |
| 2026-12-14 | Mon | 60 | 4,312 | 4,189 | 123 | 2.85 | +15.9 | 18.1 | +9.2 | 39.5 |
| 2026-12-15 | Tue | 60 | 4,307 | 4,182 | 125 | 2.90 | +16.3 | 38.7 | +11.9 | 33.8 |
| 2026-12-16 | Wed | 60 | 4,307 | 4,215 | 92 | 2.14 | +16.0 | **6.7** | *(excluded)* | — |
| 2026-12-17 | Thu | 60 | 4,293 | 4,105 | 188 | 4.38 | +15.8 | 30.2 | +9.2 | 37.6 |
| 2026-12-18 | Fri | 57 | 1,872 | 1,865 | 7 | 0.37 | +13.4 | 26.7 | +11.2 | 30.6 |
| 2026-12-19 | Sat | 53 | 797 | 790 | 7 | 0.88 | +6.3 | 36.2 | +8.2 | 41.0 |
| 2026-12-20 | Sun | 60 | 4,146 | 4,053 | 93 | 2.24 | +15.0 | 27.3 | +9.2 | 36.2 |
| **Total** | **8 days** | **60** | **28,337** | **27,580** | **757** | **2.67** | — | — | — | — |

* **Unmatched planned trips** (stored in the warehouse column `missed_rides`) are scheduled GTFS trips with no matching SIRI vehicle record. Missing SIRI observations alone do not establish a confirmed cancellation.
* **Duration Δ** is the actual minus planned ride duration, averaged with a weight per matched ride.
* **Stop delay** is the actual minus planned arrival at the stop, weighted by valid observations.
* **On time** means between −2 and +5 minutes of the planned arrival.
* **Stop coverage** is the share of planned stops for which OpenBus has a GPS point within 200 m.
* Any day whose stop coverage is below half of the median day (`STOP_COVERAGE_MIN_RATIO`) is excluded from stop-delay averages: here `2026-12-16` at `6.7%`.

## Weekdays vs. weekend

| | Days | Planned trips / day | Unmatched % | Duration Δ (min) | Stop delay (min) |
|---|---:|---:|---:|---:|---:|
| Weekdays (Sun–Thu) | 6 | 4,278 | 2.89 | +15.6 | +9.8 |
| Weekend (Fri–Sat) | 2 | 1,335 | 0.52 | +11.3 | +10.1 |

Both rows are weighted by volume, not averaged day by day.

## Findings

- **757 of 28,337 planned trips (2.67%) are unmatched planned trips** (no matching SIRI record). On weekdays this is `2.89%`, peaking on Thursday `2026-12-17` at `4.38%`. Weekends carry about a third of weekday volume and show `0.52%` unmatched planned trips.
- **Weekday rides take about 16 minutes longer than planned.** On Saturday, when traffic is light, the gap drops to about 6 minutes.
- **Buses reach a stop 9.8 minutes late on average on weekdays.** Only 31–41% of observed stop arrivals are on time.
- **Line 143 on `2026-12-15` is far worse than the average.** Its stops average 18.4 minutes of delay (P90: 33.8 minutes), and only 18% of its arrivals are on time.
- **Operators with the highest share of unmatched planned trips** (operators with more than 500 planned trips): Superbus `9.9%` and United Tours `9.5%`, followed by Metropoline at `4.8%`, against `2.6–2.7%` for Dan and Electra Afikim.

## Screenshots

Multi-day trends. `2026-12-16` is left out of the stop-delay line because of its low coverage:

![Trends tab](images/results/trends.png)

Stop-level delays for `2026-12-20`:

![Stop delays tab](images/results/stops.png)

Operators and worst lines for `2026-12-20`:

![Operators tab](images/results/ops.png)

## Data caveats

- **Unmatched planned trips are not proven cancellations.** A scheduled GTFS trip without a matching SIRI record can reflect a cancelled trip, a missing GPS feed, or an upstream matching gap.
- **Stop coverage is partial at the source.** OpenBus Stride fills the nearest GPS point for only part of the SIRI stops (`6.7%` to `38.7%` of planned stops per day here). Coverage is therefore judged relative to the median day (`STOP_COVERAGE_MIN_RATIO`), not a fixed floor.
- **The latest day is still being filled.** In the 07:00 run on `2026-12-21`, the stop delay for `2026-12-20` came out at −1.7 min; re-run later that day, it converged to `+9.2` min. Re-run the most recent day after 1–2 days.
- **Comparable days require the recorded fixed line list.** Without `BATCH_LINE_REFS`, each day selects its own busiest lines from local pings, making weekday and weekend totals incomparable. The exact ordered list used for this table is saved in [`docs/run_manifest.json`](run_manifest.json).

## Route comparison pilot

Verified on 27 December 2026 with the local warehouse. The ordered pair from Azrieli Center (`21472`) to HaHagana station (`20353`) covers 13–20 December 2026, all service days, 08:00–08:59 in Israel. Only December 15 and 18 passed coverage for both lines. The API and Streamlit withheld the winner because at least four shared dates are needed.

| Line | Scheduled before filtering | Retained | Valid destination observations | Timed segments |
|---|---:|---:|---:|---:|
| 71 | 33 | 8 | 7 | 6 |
| 83 | 21 | 6 | 6 | 5 |

The [Open-Meteo](https://open-meteo.com/) pilot loaded 264 archive hours and 72 forecast hours for one site. A repeated archive run reused the original Mongo snapshot and retrieval timestamp. PostgreSQL retained one version per hour for that run. All 54 scheduled rides had matched weather. Both shared dates were dry at the selected hour, so the pilot cannot establish a wet-weather effect. Hourly precipitation was grouped as dry below 0.1 mm and wet otherwise, with missing amounts kept separate. Weather data is provided under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

**Synthetic examples.** The complete example ranks A first by reliability score (86 against 80) and B first for typical time (11 against 14 minutes). The separate eight-Tuesday weather example gives A dry and wet P90 times of 18 and 23 minutes, and B 21 and 32 minutes. Each bar represents 20 valid segments over four dates. These examples check calculation and display behavior. They do not measure predictive improvement.

![Expo web preview of the synthetic reliability example in Hebrew](images/results/route-comparison-mobile.png)

![Synthetic wet and dry segment times in the sixth Streamlit tab](images/results/route-comparison.png)

The [setup instructions](../README.md#scenario-c-quick-start) cover the Expo and Python clients. The review used Python 3.10 locally and Python 3.12 for the locked API tests. The containers reported FastAPI 0.169.0 and Streamlit 1.69.0. Streamlit 1.65.0 was also tested locally. Expo SDK 52 exported Android, iOS and web bundles. The browser check used the web app at a 390-pixel viewport with local FastAPI and PostgreSQL. Native handset behavior remains unverified.

## Reproduce

Reproducing the exact numbers above on a fresh clone requires the recorded ordered
`BATCH_LINE_REFS` (and `BATCH_STOP_MAX_LINES=10`) from
[`docs/run_manifest.json`](run_manifest.json). Running `python -m batch.cli top-lines --date D`
alone cannot recover this historical set on a fresh clone because `top-lines` ranks lines from
the 7 days of local pings stored in MongoDB ending on date `D`. Order also matters because
only the first `BATCH_STOP_MAX_LINES` (10) lines receive stop-level extraction.

Add the recorded configuration from [`docs/run_manifest.json`](run_manifest.json) to `.env`:

```bash
BATCH_STOP_MAX_LINES=10
BATCH_LINE_REFS=43392,43393,17905,18216,17007,17011,1157,17546,1182,1159,17510,1086,9807,17006,9809,17511,9808,17545,9493,18079,17827,18223,1104,37792,17514,17826,17515,42802,1107,38330,9867,18217,1128,1110,17516,17421,1105,17016,37794,9854,17004,42027,17517,9853,18118,42803,23378,42804,17786,37173,1095,17423,9855,17518,17685,17499,17500,1091,1027,17531
```

Then start the batch stack, trigger `transit_daily_batch` in Airflow once per day with
`{"service_date": "2026-12-13"}` through `"2026-12-20"`, and open the dashboard:

```bash
docker compose --profile batch up -d
docker compose --profile dashboard up -d dashboard   # http://127.0.0.1:8501
```

The recorded line list reproduces the selection. OpenBus may revise historical
observations, so rerun totals can differ. For an immediate,
deterministic demo with an empty warehouse, use the synthetic route-comparison examples
(`COMPARE_DEMO_ENABLED=true`) in [the route comparison quick start](../README.md#scenario-c-quick-start).
