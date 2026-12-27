"""Shared, dependency-free stop coverage policy for dashboards and comparisons."""

import os
import statistics

# OpenBus Stride fills the nearest GPS point for only a fraction of SIRI stops (~10% on a
# normal day), and for the latest day it is still being filled. Coverage is therefore judged
# relative to the other loaded days: a day below this share of the median coverage is treated
# as incomplete, and its stop delay is left out of averages instead of skewing them.
STOP_COVERAGE_MIN_RATIO = float(os.getenv("STOP_COVERAGE_MIN_RATIO", "0.5"))


def mask_incomplete_stop_days(rows: list[dict]) -> list[dict]:
    """Blank out stop KPIs of days whose stop coverage is far below the typical day."""
    coverages = sorted(
        float(r["stop_coverage_pct"]) for r in rows if r.get("stop_coverage_pct") is not None
    )
    median = statistics.median(coverages) if coverages else 0.0
    min_coverage = STOP_COVERAGE_MIN_RATIO * median
    for row in rows:
        coverage = row.get("stop_coverage_pct")
        complete = coverage is not None and float(coverage) > 0 and float(coverage) >= min_coverage
        row["stop_data_complete"] = complete
        if not complete:
            row["avg_stop_delay_min"] = None
            row["stop_on_time_pct"] = None
    return rows
