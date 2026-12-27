"""Deterministic offline fixtures for route comparison, weather breakdown, and line history.

Every fixture constructs raw ride, coverage, and optional weather rows and runs them through
the real calculation in `dashboard.comparison` with zero database or network access.
"""

from __future__ import annotations

import os
from datetime import date, datetime, timedelta, timezone

from dashboard.comparison import ISRAEL_TZ, compare_rows

FIXTURE_NAMES = ("complete", "sparse", "weather")
PUBLIC_FIXTURE_NAMES = ("complete", "sparse")

DEMO_REFERENCE_TODAY = date(2026, 12, 27)

DEMO_STOPS = {
    1001: {"stop_key": 1001, "name": "Central Library", "city": "Demo City"},
    2001: {"stop_key": 2001, "name": "University Gate", "city": "Demo City"},
    21472: {"stop_key": 21472, "name": "Azrieli Center / Menachem Begin Road", "city": "Tel Aviv"},
    20353: {"stop_key": 20353, "name": "HaHagana railway station / HaHarash", "city": "Tel Aviv"},
}


def is_demo_enabled() -> bool:
    """Return True only when an operator explicitly enables demo fixtures via env var."""
    return os.getenv("COMPARE_DEMO_ENABLED", "false").strip().lower() == "true"


def _israel_dow(day: date) -> int:
    return ((day.weekday() + 1) % 7) + 1


def _date_key(day: date) -> int:
    return int(day.strftime("%Y%m%d"))


def _make_ride(
    *,
    ride_id: int,
    day: date,
    minute_offset: int,
    line_key: int,
    line_number: str,
    operator_key: int,
    operator_name: str,
    route_name: str,
    route_direction: str,
    board_seq: int,
    exit_seq: int,
    scheduled_min: int,
    is_executed: bool,
    board_delay: float | None,
    exit_delay: float | None,
    board_hour: int = 8,
) -> dict:
    local_board = datetime(
        day.year, day.month, day.day, board_hour, minute_offset % 60, tzinfo=ISRAEL_TZ
    )
    board_at = local_board.astimezone(timezone.utc)
    exit_at = board_at + timedelta(minutes=scheduled_min)

    board_seen = (
        board_at + timedelta(minutes=board_delay)
        if is_executed and board_delay is not None
        else None
    )
    exit_seen = (
        exit_at + timedelta(minutes=exit_delay) if is_executed and exit_delay is not None else None
    )

    return {
        "gtfs_ride_id": ride_id,
        "line_key": line_key,
        "operator_key": operator_key,
        "date_key": _date_key(day),
        "board_seq": board_seq,
        "exit_seq": exit_seq,
        "board_at": board_at,
        "exit_at": exit_at,
        "board_seen": board_seen,
        "exit_seen": exit_seen,
        "board_delay": board_delay if is_executed else None,
        "exit_delay": exit_delay if is_executed else None,
        "pair_count": 1,
        "is_executed": is_executed,
        "full_date": day,
        "day_of_week": _israel_dow(day),
        "line_number": line_number,
        "route_name": route_name,
        "route_direction": route_direction,
        "operator_name": operator_name,
    }


def build_complete_fixture() -> tuple[dict, list[dict], list[dict], None]:
    """Build the Section 5 deterministic fixture (lines A=9001 and B=9002, 5 Tuesdays)."""
    tuesdays = [
        date(2026, 11, 3),
        date(2026, 11, 10),
        date(2026, 11, 17),
        date(2026, 11, 24),
        date(2026, 12, 1),
    ]

    # Exact Section 5 composition (100 planned rides per line, distributed round-robin).
    specs_a: list[tuple[bool, float | None, float | None]] = (
        [(True, 3.0, 3.0)] * 32
        + [(True, -1.0, 3.0)] * 8
        + [(True, None, 3.0)] * 5
        + [(True, None, 13.0)] * 5
        + [(True, None, None)] * 45
        + [(False, None, None)] * 5
    )
    specs_b: list[tuple[bool, float | None, float | None]] = (
        [(True, 3.0, 3.0)] * 40 + [(True, 1.0, 11.0)] * 10 + [(True, None, None)] * 50
    )

    rides: list[dict] = []
    ride_id = 900_001

    for idx, (executed, b_delay, e_delay) in enumerate(specs_a):
        day = tuesdays[idx % len(tuesdays)]
        slot = idx // len(tuesdays)
        rides.append(
            _make_ride(
                ride_id=ride_id,
                day=day,
                minute_offset=slot * 2 + 5,
                line_key=9001,
                line_number="A",
                operator_key=90,
                operator_name="Demo Transit",
                route_name="Central Library - University Gate",
                route_direction="1",
                board_seq=4,
                exit_seq=10,
                scheduled_min=14,
                is_executed=executed,
                board_delay=b_delay,
                exit_delay=e_delay,
            )
        )
        ride_id += 1

    for idx, (executed, b_delay, e_delay) in enumerate(specs_b):
        day = tuesdays[idx % len(tuesdays)]
        slot = idx // len(tuesdays)
        rides.append(
            _make_ride(
                ride_id=ride_id,
                day=day,
                minute_offset=slot * 2 + 6,
                line_key=9002,
                line_number="B",
                operator_key=90,
                operator_name="Demo Transit",
                route_name="Central Library - University Gate",
                route_direction="1",
                board_seq=2,
                exit_seq=7,
                scheduled_min=11,
                is_executed=executed,
                board_delay=b_delay,
                exit_delay=e_delay,
            )
        )
        ride_id += 1

    coverage = [
        {
            "date_key": _date_key(day),
            "line_key": line_key,
            "operator_key": 90,
            "stop_coverage_pct": 55.0,
        }
        for day in tuesdays
        for line_key in (9001, 9002)
    ]

    request = {
        "origin": 1001,
        "destination": 2001,
        "line_keys": [9001, 9002],
        "operator_key": 90,
        "history_from": "2026-11-03",
        "history_to": "2026-12-01",
        "weekday": "tue",
        "board_hour": 8,
        "day_offset": 0,
        "preference": "reliable",
        "weather": "all",
    }
    return request, rides, coverage, None


def build_sparse_fixture() -> tuple[dict, list[dict], list[dict], None]:
    """Build the Section 3 Tel Aviv pilot replay (lines 71=43959 and 83=43399, Dec 13-20)."""
    shared_days = [date(2026, 12, 15), date(2026, 12, 18)]
    excluded_days = [
        date(2026, 12, 13),
        date(2026, 12, 14),
        date(2026, 12, 16),
        date(2026, 12, 17),
        date(2026, 12, 19),
        date(2026, 12, 20),
    ]

    # Shared-date rides reproduce exact Section 3 counts:
    # Line 71: 8 planned, 8 matched, 7 valid_dest, 2 on_time, 6 pairs
    shared_71: list[tuple[bool, float | None, float | None]] = (
        [(True, 1.0, 2.0)] * 2
        + [(True, 1.0, 9.0)] * 4
        + [(True, None, 8.0)] * 1
        + [(True, None, None)] * 1
    )
    # Non-shared rides -> pre-coverage totals: 33 planned, 30 matched, 10 dest, 2 on-time, 9 pairs
    other_71: list[tuple[bool, float | None, float | None]] = (
        [(True, 1.0, 10.0)] * 3 + [(True, None, None)] * 19 + [(False, None, None)] * 3
    )

    # Line 83: 6 planned, 6 matched, 6 valid_dest, 5 on_time, 5 pairs
    shared_83: list[tuple[bool, float | None, float | None]] = (
        [(True, 1.0, 2.0)] * 4 + [(True, 1.0, 8.0)] * 1 + [(True, None, 3.0)] * 1
    )
    # Non-shared rides reach pre-coverage totals: 21 planned, 21 matched, 6 dest, 5 on-time, 5 pairs
    other_83: list[tuple[bool, float | None, float | None]] = [(True, None, None)] * 15

    rides: list[dict] = []
    ride_id = 710_001

    def _add_group(specs, days, *, line_key, line_number, board_seq, exit_seq, scheduled_min):
        nonlocal ride_id
        for idx, (executed, b_delay, e_delay) in enumerate(specs):
            day = days[idx % len(days)]
            slot = idx // len(days)
            rides.append(
                _make_ride(
                    ride_id=ride_id,
                    day=day,
                    minute_offset=(slot * 7 + 5) % 55,
                    line_key=line_key,
                    line_number=line_number,
                    operator_key=16,
                    operator_name="Superbus",
                    route_name="Tel Aviv - Rishon LeZion",
                    route_direction="2",
                    board_seq=board_seq,
                    exit_seq=exit_seq,
                    scheduled_min=scheduled_min,
                    is_executed=executed,
                    board_delay=b_delay,
                    exit_delay=e_delay,
                )
            )
            ride_id += 1

    _add_group(
        shared_71,
        shared_days,
        line_key=43959,
        line_number="71",
        board_seq=18,
        exit_seq=24,
        scheduled_min=15,
    )
    _add_group(
        other_71,
        excluded_days,
        line_key=43959,
        line_number="71",
        board_seq=18,
        exit_seq=24,
        scheduled_min=15,
    )
    _add_group(
        shared_83,
        shared_days,
        line_key=43399,
        line_number="83",
        board_seq=3,
        exit_seq=8,
        scheduled_min=14,
    )
    _add_group(
        other_83,
        excluded_days,
        line_key=43399,
        line_number="83",
        board_seq=3,
        exit_seq=8,
        scheduled_min=14,
    )

    # Only Dec 15 and Dec 18 pass stop coverage for both lines (Dec 13 is below half the median;
    # other days lack usable stop observations).
    coverage: list[dict] = []
    for line_key in (43959, 43399):
        for day in shared_days:
            coverage.append(
                {
                    "date_key": _date_key(day),
                    "line_key": line_key,
                    "operator_key": 16,
                    "stop_coverage_pct": 40.0,
                }
            )
        coverage.append(
            {
                "date_key": _date_key(date(2026, 12, 13)),
                "line_key": line_key,
                "operator_key": 16,
                "stop_coverage_pct": 10.0,
            }
        )
        for day in excluded_days[1:]:
            coverage.append(
                {
                    "date_key": _date_key(day),
                    "line_key": line_key,
                    "operator_key": 16,
                    "stop_coverage_pct": None,
                }
            )

    request = {
        "origin": 21472,
        "destination": 20353,
        "line_keys": [43959, 43399],
        "operator_key": 16,
        "history_from": "2026-12-13",
        "history_to": "2026-12-20",
        "weekday": "all",
        "board_hour": 8,
        "day_offset": 0,
        "preference": "reliable",
        "weather": "all",
    }
    return request, rides, coverage, None


def build_weather_fixture(
    drop_one_wet_date: bool = False,
) -> tuple[dict, list[dict], list[dict], dict[datetime, dict]]:
    """Build the Section 6 8-Tuesday weather fixture (4 dry Tuesdays, 4 wet Tuesdays)."""
    tuesdays = [date(2026, 10, 13) + timedelta(days=7 * i) for i in range(8)]
    dry_days = set(tuesdays[:4])

    rides: list[dict] = []
    weather: dict[datetime, dict] = {}
    ride_id = 800_001
    fetched_at = datetime(2026, 12, 5, 4, 15, tzinfo=timezone.utc)

    for day_idx, day in enumerate(tuesdays):
        is_dry = day in dry_days
        a_observed = 18.0 if is_dry else 23.0
        b_observed = 21.0 if is_dry else 32.0

        # Scheduled segment = 15 min, origin delay = 0, dest delay = observed - 15.
        for slot in range(5):
            ride_a = _make_ride(
                ride_id=ride_id,
                day=day,
                minute_offset=slot * 10 + 5,
                line_key=9001,
                line_number="A",
                operator_key=90,
                operator_name="Demo Transit",
                route_name="Central Library - University Gate",
                route_direction="1",
                board_seq=4,
                exit_seq=10,
                scheduled_min=15,
                is_executed=True,
                board_delay=0.0,
                exit_delay=a_observed - 15.0,
            )
            rides.append(ride_a)
            ride_id += 1

            ride_b = _make_ride(
                ride_id=ride_id,
                day=day,
                minute_offset=slot * 10 + 6,
                line_key=9002,
                line_number="B",
                operator_key=90,
                operator_name="Demo Transit",
                route_name="Central Library - University Gate",
                route_direction="1",
                board_seq=2,
                exit_seq=7,
                scheduled_min=15,
                is_executed=True,
                board_delay=0.0,
                exit_delay=b_observed - 15.0,
            )
            rides.append(ride_b)
            ride_id += 1

            hour_start = ride_a["board_at"].replace(minute=0, second=0, microsecond=0)
            precip = 0.0 if is_dry else 0.7
            if drop_one_wet_date and day_idx == len(tuesdays) - 1:
                precip = None
            weather[hour_start] = {
                "hour_start_utc": hour_start,
                "precipitation_mm": precip,
                "probability_pct": None,
                "fetched_at": fetched_at,
                "model_run_at": None,
                "source_kind": "archive",
                "site_key": "demo-central-v1",
            }

    coverage = [
        {
            "date_key": _date_key(day),
            "line_key": line_key,
            "operator_key": 90,
            "stop_coverage_pct": 60.0,
        }
        for day in tuesdays
        for line_key in (9001, 9002)
    ]

    request = {
        "origin": 1001,
        "destination": 2001,
        "line_keys": [9001, 9002],
        "operator_key": 90,
        "history_from": tuesdays[0].isoformat(),
        "history_to": tuesdays[-1].isoformat(),
        "weekday": "tue",
        "board_hour": 8,
        "day_offset": 0,
        "preference": "reliable",
        "weather": "all",
    }
    return request, rides, coverage, weather


def build_line_history_pilot_fixture() -> tuple[dict, dict, dict]:
    """Build the Section 5 (`telegram-bot.md`) Sunday Line 71 single-line history fixture."""
    request = {
        "line_key": 43959,
        "operator_key": 16,
        "weekday": "sun",
        "departure_hour": 8,
        "history_from": "2026-12-13",
        "history_to": "2026-12-20",
    }
    row = {
        "planned": 10,
        "matched": 8,
        "service_days": 2,
        "duration_samples": 8,
        "duration_days": 2,
        "duration_minutes": [95.5, 103.9],
        "last_service_date": date(2026, 12, 20),
    }
    line_info = {
        "line_key": 43959,
        "operator_key": 16,
        "operator_name": "Superbus",
        "line_number": "71",
        "route_name": "Tel Aviv - Rishon LeZion",
        "route_direction": "2",
    }
    return request, row, line_info


def run_example(name: str, preference: str = "reliable", weather: str = "all") -> dict:
    """Run a named demo fixture through `compare_rows()` with zero database access."""
    fixture_name = (name or "").strip().lower()
    if fixture_name == "complete":
        req, rides, coverage, weather_data = build_complete_fixture()
        latest_date = date(2026, 12, 1)
    elif fixture_name == "sparse":
        req, rides, coverage, weather_data = build_sparse_fixture()
        latest_date = date(2026, 12, 20)
    elif fixture_name == "weather":
        req, rides, coverage, weather_data = build_weather_fixture()
        latest_date = date(2026, 12, 1)
    else:
        raise ValueError(f"Unknown fixture '{name}'. Expected one of: {', '.join(FIXTURE_NAMES)}")

    req = {**req, "preference": preference, "weather": weather}
    return compare_rows(
        req,
        rides,
        coverage,
        weather=weather_data,
        source="demo",
        fixture=fixture_name,
        latest_service_date=latest_date,
        today_il=DEMO_REFERENCE_TODAY,
    )
