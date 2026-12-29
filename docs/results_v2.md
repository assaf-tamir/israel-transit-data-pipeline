# Results: one week of plan vs. actual (2026-12-13 → 2026-12-20)

This report separates five distinct datasets verified across the project: (a) the historical **Fixed-60-Line Backfill** (`run_manifest.json`), (b) the earlier **Pre-Manifest `9895bff` Snapshot** shown in the older 5-tab dashboard screenshots, (c) the **Short Route-Comparison Pilot**, (d) the **Extended Route Comparison** on Tel Aviv lines 71 and 83, and (e) the **Synthetic Demo Examples**.

## Fixed-60-Line Backfill (historical run)

The [run manifest](run_manifest.json) (`run_id: 2026-12-13_to_2026-12-20_fixed60`) reconstructs the eight-day backfill from the
[report at 9be51c5](https://github.com/assaf-tamir/israel-transit-data-pipeline/blob/9be51c5778c720b4cd34c5fb10d3c8308e06bb65/docs/results.md).
That report records eight passing quality checks per day. The extraction timestamp (`extracted_at: null`)
and execution revision (`execution_commit: null`) were not recorded. The results below describe that historical run.

**Scope.** The same ordered set of 60 lines every day (`BATCH_LINE_REFS` in
[`run_manifest.json`](run_manifest.json)):
- line 143 in both directions (`43392`, `43393`, Superbus, Holon ↔ Petah Tikva), placed first
  so it is included in stop-level extraction (`BATCH_STOP_MAX_LINES=10`);
- the 58 busiest lines by GPS pings on `2026-12-16`.

On Friday and Saturday only 57 and 53 of these lines operate. Stop-level delays cover the
first 10 lines of the ordered set.

### Daily summary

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

### Weekdays vs. weekend

| | Days | Planned trips / day | Unmatched % | Duration Δ (min) | Stop delay (min) |
|---|---:|---:|---:|---:|---:|
| Weekdays (Sun–Thu) | 6 | 4,278 | 2.89 | +15.6 | +9.8 |
| Weekend (Fri–Sat) | 2 | 1,335 | 0.52 | +11.3 | +10.1 |

Both rows are weighted by volume, not averaged day by day (the weekday stop-delay mean `+9.8` min excludes `2026-12-16`).

### Findings

- **757 of 28,337 planned trips (2.67%) are unmatched planned trips** (no matching SIRI record). On weekdays this is `2.89%`, peaking on Thursday `2026-12-17` at `4.38%`. Weekends carry about a third of weekday volume and show `0.52%` unmatched planned trips.
- **Weekday rides take about 16 minutes longer than planned.** On Saturday, when traffic is light, the gap drops to about 6 minutes.
- **Buses reach a stop 9.8 minutes late on average on weekdays.** Only 31–41% of observed stop arrivals are on time.
- **Line 143 on `2026-12-15` is far worse than the average.** Its stops average 18.4 minutes of delay (P90: 33.8 minutes), and only 18% of its arrivals are on time.
- **Operators with the highest share of unmatched planned trips** (operators with more than 500 planned trips): Superbus `9.9%` and United Tours `9.5%`, followed by Metropoline at `4.8%`, against `2.6–2.7%` for Dan and Electra Afikim.

## Historical Pre-Manifest `9895bff` Snapshot (5-tab screenshots)

The three dashboard screenshots below (`images/results/trends.png`, `stops.png`, and `ops.png`) are **historical 5-tab captures from pre-manifest commit `9895bff` (21 Dec 2026)**. That earlier run selected the 60 busiest lines on `2026-12-16` *without* forcing line 143 first (`28,175` planned trips, `27,481` matched, `694` unmatched = `2.46%`, and `+8.6 min` stop delay on `2026-12-20`), prior to the `28,337` / `2.67%` / `+9.8 min` manifest run above and before Tab 6 (`השוואת קווים`) and updated `"נסיעות ללא תיעוד ביצוע"` labels were added.

Multi-day trends (`9895bff` snapshot; `2026-12-16` excluded from stop-delay line for low coverage):

![Historical 5-tab Trends tab from 9895bff](images/results/trends.png)

Stop-level delays for `2026-12-20` (`9895bff` snapshot):

![Historical 5-tab Stop delays tab from 9895bff](images/results/stops.png)

Operators and worst lines for `2026-12-20` (`9895bff` snapshot):

![Historical 5-tab Operators tab from 9895bff](images/results/ops.png)

## Data caveats

- **Unmatched planned trips are not proven cancellations.** A scheduled GTFS trip without a matching SIRI record can reflect a cancelled trip, a missing GPS feed, or an upstream matching gap.
- **Stop coverage is partial at the source.** OpenBus Stride fills the nearest GPS point for only part of the SIRI stops (`6.7%` to `38.7%` of planned stops per day in the fixed-60 run). Coverage is therefore judged relative to the median day (`STOP_COVERAGE_MIN_RATIO`), not a fixed floor.
- **The latest day is still being filled.** In the 07:00 run on `2026-12-21`, the stop delay for `2026-12-20` came out at −1.7 min; re-run later that day, it converged to `+9.2` min. Re-run the most recent day after 1–2 days.
- **Comparable days require the recorded fixed line list.** Without `BATCH_LINE_REFS`, each day selects its own busiest lines from local pings, making weekday and weekend totals incomparable. The exact ordered list used for the fixed-60 table is saved in [`docs/run_manifest.json`](run_manifest.json).

## Route comparison pilot

### Short Pilot (2026-12-13 → 2026-12-20, historical)

Verified on 27 December 2026 with the local warehouse. The ordered pair from Azrieli Center (`21472`) to HaHagana station (`20353`) covers 13–20 December 2026, all service days, 08:00–08:59 in Israel. Only December 15 and 18 passed coverage for both lines (`2` shared days). The API and Streamlit withheld the winner (`winner=null`, `insufficient_evidence`) because at least four shared dates are needed.

| Line | Scheduled before filtering | Retained | Valid destination observations | Timed segments |
|---|---:|---:|---:|---:|
| 71 (`43959`) | 33 | 8 | 7 | 6 |
| 83 (`43399`) | 21 | 6 | 6 | 5 |

The [Open-Meteo](https://open-meteo.com/) pilot loaded 264 archive hours (`source_kind='archive'`) and 72 forecast hours (`source_kind='forecast'`) for one site (`tlv-azrieli-v1`). A repeated archive run reused the original Mongo snapshot and retrieval timestamp. PostgreSQL retained one version per hour for that run. All 54 scheduled rides had matched archive weather. Both shared dates were dry at the selected hour, so the pilot cannot establish a wet-weather effect. Hourly precipitation is grouped as dry below `0.1 mm` and wet otherwise, with missing amounts kept separate (`unknown`). Weather data is provided under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

### Extended Route Comparison (Azrieli `21472` → HaHagana `20353`, Lines 71 & 83, historical)

Measured on 27 December 2026 against the local warehouse (`transit_dwh`, ~86 MB):

- **08:00–08:59, all service days (`11` shared days):** **Line 83 (`43399`)** leads with reliability score **`77/100`** (`33/33` matched, `23/30` on time, `29` timed pairs, P50 `9.3 min`, P90 `10.2 min`) versus **Line 71 (`43959`)** at **`52/100`** (`39/39` matched, `15/29` on time, `26` timed pairs, P50 `10.0 min`, P90 `15.6 min`). `200` of `200` rides matched [Open-Meteo](https://open-meteo.com/) archive precipitation (`source_kind='archive'`, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)); wet-only splits (`3–4` shared wet days) returned `insufficient_evidence`.
- **Date-window note:** The text/manifest filter cites `2026-10-30 – 2026-12-22`, whereas `images/results/route-comparison-71-83.png` shows the default 84-day window (`2026-09-30 – 2026-12-22`). Both windows cover the same 11 shared service dates present in the local warehouse and yield identical scores (`77` vs `52`).
- **Other time slices (`2026-10-30 – 2026-12-22`):** `07:00–07:59` all days — Line 83 `70/100` vs Line 71 `68/100` (Line 71 slightly faster on typical rides by under 1 min); `07:00–07:59` Fridays — Line 83 `73/100` vs Line 71 `70/100`; `11:00–11:59` Fridays — **Line 71** `45/100` vs Line 83 `42/100`.

![Expo web preview of Lines 71 and 83 at 08:00 across 11 shared days](images/results/route-comparison-71-83.png)

### Synthetic Demo Examples (`dashboard/comparison_examples.py`)

Three deterministic offline fixtures (`complete`, `sparse`, `weather`) execute directly through `dashboard/comparison.py` without a database to verify calculation and display behavior (not real transit measurements):

- **`complete`:** Ranks Line A first by reliability score (`86/100`, P50 `14` min, P90 `18` min) and Line B first for typical time (`80/100`, P50 `11` min, P90 `21` min).
- **`sparse`:** Mirrors the Short Pilot counts (`71`: `33→8→7→6`; `83`: `21→6→6→5`; `2` shared dates; `winner=null`).
- **`weather`:** Eight Tuesdays (`4` dry, `4` wet); overall scores are A `50/100` vs B `0/100`, with A dry/wet P90 times of `18` and `23` minutes and B `21` and `32` minutes (20 segments over four dates per bar). *(Note: in `images/results/route-comparison.png`, the RTL bidi layout visually renders `<0.1` as `>0.1` and `≥0.1` as `≤0.1` in the chart caption/legend.)*

![Expo web preview of the synthetic reliability example in Hebrew](images/results/route-comparison-mobile.png)

![Synthetic wet and dry segment times in the sixth Streamlit tab](images/results/route-comparison.png)

The [setup instructions](../README_v2.md#route-comparison-quick-start) cover the Expo and Python clients. During the 27 December 2026 verification run with local FastAPI and PostgreSQL, the environment used Python 3.10 locally and Python 3.12 for API tests; the containers reported FastAPI 0.169.0 and Streamlit 1.69.0 (Streamlit 1.65.0 was also tested locally); Expo SDK 52 exported Android, iOS, and web bundles, and the browser check ran against the web app at a 390-pixel viewport. Native handset behavior remains unverified.

## Reproduce

Reproducing the exact Fixed-60-Line Backfill numbers above on a fresh clone requires the recorded ordered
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
(`COMPARE_DEMO_ENABLED=true`) in [the route comparison quick start](../README_v2.md#route-comparison-quick-start).
