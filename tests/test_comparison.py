"""Unit tests for the shared route comparison engine, fixtures, and single-line history."""

from __future__ import annotations

import copy
from contextlib import contextmanager
from datetime import date, datetime, timedelta, timezone

import pytest

from dashboard import comparison, comparison_examples, data
from dashboard.comparison import (
    ISRAEL_TZ,
    ValidationError,
    classify_precipitation,
    compare_rows,
    discover_candidates_from_rows,
    evaluate_line_history,
    normalize_request,
    percentile_cont,
    round_half_up,
)
from dashboard.comparison_examples import (
    DEMO_REFERENCE_TODAY,
    build_complete_fixture,
    build_line_history_pilot_fixture,
    build_weather_fixture,
    is_demo_enabled,
    run_example,
)


def _make_simple_ride(
    ride_id: int,
    day: date,
    line_key: int,
    *,
    operator_key: int = 90,
    line_number: str = "A",
    board_hour: int = 8,
    minute: int = 10,
    second: int = 0,
    scheduled_min: int = 15,
    is_executed: bool = True,
    board_delay: float | None = 0.0,
    exit_delay: float | None = 0.0,
    board_seq: int = 1,
    exit_seq: int = 5,
    pair_count: int = 1,
    board_at_utc: datetime | None = None,
    exit_at_utc: datetime | None = None,
    board_seen_utc: datetime | None = None,
    exit_seen_utc: datetime | None = None,
    day_of_week: int | None = None,
) -> dict:
    if board_at_utc is None:
        local_board = datetime(
            day.year, day.month, day.day, board_hour, minute, second, tzinfo=ISRAEL_TZ
        )
        board_at_utc = local_board.astimezone(timezone.utc)
    if exit_at_utc is None:
        exit_at_utc = board_at_utc + timedelta(minutes=scheduled_min)
    if board_seen_utc is None and is_executed and board_delay is not None:
        board_seen_utc = board_at_utc + timedelta(minutes=board_delay)
    if exit_seen_utc is None and is_executed and exit_delay is not None:
        exit_seen_utc = exit_at_utc + timedelta(minutes=exit_delay)
    return {
        "gtfs_ride_id": ride_id,
        "line_key": line_key,
        "operator_key": operator_key,
        "date_key": int(day.strftime("%Y%m%d")),
        "board_seq": board_seq,
        "exit_seq": exit_seq,
        "board_at": board_at_utc,
        "exit_at": exit_at_utc,
        "board_seen": board_seen_utc,
        "exit_seen": exit_seen_utc,
        "board_delay": board_delay if is_executed else None,
        "exit_delay": exit_delay if is_executed else None,
        "pair_count": pair_count,
        "is_executed": is_executed,
        "full_date": day,
        "day_of_week": (day_of_week if day_of_week is not None else ((day.weekday() + 1) % 7) + 1),
        "line_number": line_number,
        "route_name": "Demo Route",
        "route_direction": "1",
        "operator_name": "Demo Op",
    }


def _make_coverage(days: list[date], line_keys: list[int], pct: float | None = 60.0, op: int = 90):
    return [
        {
            "date_key": int(day.strftime("%Y%m%d")),
            "line_key": lk,
            "operator_key": op,
            "stop_coverage_pct": pct,
        }
        for day in days
        for lk in line_keys
    ]


# -- Section 5: Deterministic Complete Fixture --


def test_complete_fixture_exact_section_5_table():
    reliable = run_example("complete", preference="reliable")
    assert reliable["source"] == "demo"
    assert reliable["fixture"] == "complete"
    assert reliable["status"] == "ok"
    assert reliable["winner_line_key"] == 9001
    assert reliable["shared_dates"] == [
        "2026-11-03",
        "2026-11-10",
        "2026-11-17",
        "2026-11-24",
        "2026-12-01",
    ]
    assert reliable["excluded_dates"] == []
    assert reliable["tradeoff"]["code"] == "faster_typical"
    assert reliable["tradeoff"]["line_key"] == 9002
    assert reliable["tradeoff"]["minutes"] == 3
    assert reliable["p90_advantage"]["line_key"] == 9001
    assert reliable["p90_advantage"]["minutes"] == 3

    alt_a, alt_b = reliable["alternatives"]
    assert alt_a["line_key"] == 9001
    assert alt_a["planned"] == 100
    assert alt_a["matched"] == 95
    assert alt_a["on_time"] == 45
    assert alt_a["valid_destination"] == 50
    assert alt_a["destination_coverage_pct"] == 52.63
    assert alt_a["score_raw"] == 85.5
    assert alt_a["score"] == 86
    assert alt_a["valid_pairs"] == 40
    assert alt_a["scheduled_p50_min"] == 14.0
    assert alt_a["p50_min"] == 14.0
    assert alt_a["p90_min"] == 18.0
    assert alt_a["origin_delay_p10_min"] == -1.0
    assert alt_a["destination_delay_p90_min"] == 4.0

    assert alt_b["line_key"] == 9002
    assert alt_b["planned"] == 100
    assert alt_b["matched"] == 100
    assert alt_b["on_time"] == 40
    assert alt_b["valid_destination"] == 50
    assert alt_b["destination_coverage_pct"] == 50.0
    assert alt_b["score_raw"] == 80.0
    assert alt_b["score"] == 80
    assert alt_b["valid_pairs"] == 50
    assert alt_b["scheduled_p50_min"] == 11.0
    assert alt_b["p50_min"] == 11.0
    assert alt_b["p90_min"] == 21.0
    assert alt_b["origin_delay_p10_min"] == 1.0
    assert alt_b["destination_delay_p90_min"] == 11.0

    # Switching preference to fastest flips order to B first without changing any underlying metrics.
    fastest = run_example("complete", preference="fastest")
    assert fastest["status"] == "ok"
    assert fastest["winner_line_key"] == 9002
    assert [a["line_key"] for a in fastest["alternatives"]] == [9002, 9001]
    assert fastest["alternatives"][0]["score"] == 80
    assert fastest["alternatives"][1]["score"] == 86
    assert fastest["tradeoff"]["code"] == "more_consistent"
    assert fastest["tradeoff"]["line_key"] == 9001
    assert fastest["tradeoff"]["points"] == 6


# -- Section 3: Sparse Tel Aviv Pilot Fixture --


def test_sparse_fixture_exact_section_3_counts():
    result = run_example("sparse", preference="reliable")
    assert result["source"] == "demo"
    assert result["fixture"] == "sparse"
    assert result["status"] == "insufficient_evidence"
    assert result["winner_line_key"] is None
    assert result["shared_dates"] == ["2026-12-15", "2026-12-18"]
    assert len(result["excluded_dates"]) == 6
    assert "too_few_dates" in result["reasons"]
    assert "too_few_destination_samples" in result["reasons"]
    assert "too_few_planned" in result["reasons"]

    by_key = {alt["line_key"]: alt for alt in result["alternatives"]}
    line_71 = by_key[43959]
    assert line_71["raw_planned"] == 33
    assert line_71["planned"] == 8
    assert line_71["matched"] == 8
    assert line_71["valid_destination"] == 7
    assert line_71["on_time"] == 2
    assert line_71["valid_pairs"] == 6
    assert line_71["score"] is None
    assert line_71["p50_min"] is None
    assert line_71["p90_min"] is None

    line_83 = by_key[43399]
    assert line_83["raw_planned"] == 21
    assert line_83["planned"] == 6
    assert line_83["matched"] == 6
    assert line_83["valid_destination"] == 6
    assert line_83["on_time"] == 5
    assert line_83["valid_pairs"] == 5
    assert line_83["score"] is None
    assert line_83["p50_min"] is None
    assert line_83["p90_min"] is None


# -- Section 6: Weather Breakdown Fixture --


def test_weather_fixture_dry_wet_and_dropping_one_wet_date():
    req, rides, coverage, weather = build_weather_fixture(drop_one_wet_date=False)
    full = compare_rows(
        req,
        rides,
        coverage,
        weather=weather,
        source="demo",
        fixture="weather",
        today_il=DEMO_REFERENCE_TODAY,
    )
    assert full["weather_status"] == "complete"
    assert full["weather_attribution"]["provider"] == "Open-Meteo"
    assert full["weather_attribution"]["license"] == "CC BY 4.0"
    assert len(full["shared_dates"]) == 8
    assert all(a["valid_pairs"] == 40 for a in full["alternatives"])

    wb = full["weather_breakdown"]
    assert wb["matched_rides"] == 80
    assert wb["weather_match_rate_pct"] == 100.0
    by_line = {row["line_key"]: row for row in wb["by_line"]}
    assert by_line[9001]["dry_p90_min"] == 18.0
    assert by_line[9001]["wet_p90_min"] == 23.0
    assert by_line[9001]["p90_diff_min"] == 5.0
    assert by_line[9001]["dry_pairs"] == 20
    assert by_line[9001]["wet_pairs"] == 20

    assert by_line[9002]["dry_p90_min"] == 21.0
    assert by_line[9002]["wet_p90_min"] == 32.0
    assert by_line[9002]["p90_diff_min"] == 11.0
    assert by_line[9002]["dry_pairs"] == 20
    assert by_line[9002]["wet_pairs"] == 20

    # Remove one wet date's weather report -> wet estimates disappear, dry stays, all-weather keeps 40/line.
    req_d, rides_d, cov_d, weather_d = build_weather_fixture(drop_one_wet_date=True)
    partial = compare_rows(
        req_d,
        rides_d,
        cov_d,
        weather=weather_d,
        source="demo",
        fixture="weather",
        today_il=DEMO_REFERENCE_TODAY,
    )
    assert partial["weather_status"] == "partial"
    assert len(partial["shared_dates"]) == 8
    assert all(a["valid_pairs"] == 40 for a in partial["alternatives"])

    by_line_p = {row["line_key"]: row for row in partial["weather_breakdown"]["by_line"]}
    assert by_line_p[9001]["dry_p90_min"] == 18.0
    assert by_line_p[9002]["dry_p90_min"] == 21.0
    assert by_line_p[9001]["wet_p90_min"] is None
    assert by_line_p[9002]["wet_p90_min"] is None
    assert by_line_p[9001]["p90_diff_min"] is None
    assert by_line_p[9002]["p90_diff_min"] is None

    # Requesting weather="wet" on sparse wet dates keeps a clearly labeled all_weather_fallback.
    wet_req = {**req_d, "weather": "wet"}
    wet_res = compare_rows(
        wet_req, rides_d, cov_d, weather=weather_d, source="demo", today_il=DEMO_REFERENCE_TODAY
    )
    assert wet_res["status"] == "insufficient_evidence"
    assert wet_res["winner_line_key"] is None
    assert "too_few_wet_dates" in wet_res["reasons"]
    assert wet_res["all_weather_fallback"] is not None
    assert wet_res["all_weather_fallback"]["status"] == "ok"
    assert len(wet_res["all_weather_fallback"]["shared_dates"]) == 8


def test_weather_unavailable_and_duplicate_versions_do_not_multiply_rides():
    req, rides, coverage, weather = build_weather_fixture(drop_one_wet_date=False)
    wet_req = {**req, "weather": "wet"}
    no_weather = compare_rows(wet_req, rides, coverage, weather=None, today_il=DEMO_REFERENCE_TODAY)
    assert no_weather["status"] == "insufficient_evidence"
    assert no_weather["weather_status"] == "unavailable"
    assert "weather_unavailable" in no_weather["reasons"]
    assert no_weather["all_weather_fallback"]["status"] == "ok"

    # Passing multiple weather versions as a list picks newest fetched_at and never duplicates rides.
    dup_list = []
    for row in weather.values():
        older = {
            **row,
            "precipitation_mm": 9.9,
            "fetched_at": datetime(2026, 12, 1, 1, 0, tzinfo=timezone.utc),
        }
        dup_list.extend([older, row])
    deduped = compare_rows(req, rides, coverage, weather=dup_list, today_il=DEMO_REFERENCE_TODAY)
    assert deduped["weather_breakdown"]["matched_rides"] == 80
    assert deduped["weather_breakdown"]["by_line"][0]["dry_p90_min"] == 18.0


def test_classify_precipitation_boundaries():
    assert classify_precipitation(0.0) == "dry"
    assert classify_precipitation(0.09) == "dry"
    assert classify_precipitation(0.1) == "wet"
    assert classify_precipitation(0.7) == "wet"
    assert classify_precipitation(None) == "unknown"
    assert classify_precipitation(float("nan")) == "unknown"


# -- Rounding, Percentiles, Timezone, DST, Midnight & Hour Boundaries --


def test_round_half_up_and_percentile_cont():
    assert round_half_up(85.5) == 86
    assert round_half_up(80.5) == 81
    assert round_half_up(80.49) == 80
    assert percentile_cont([], 0.5) is None
    assert percentile_cont([12.0], 0.9) == 12.0
    assert percentile_cont([3.0] * 45 + [13.0] * 5, 0.90) == pytest.approx(4.0)


def test_israel_dst_fall_back_duration_and_hour_matching():
    # Israel DST ends Sunday 2026-10-25 at 02:00 IDT -> 01:00 IST.
    # 01:50 IDT (22:50 UTC Oct 24) to 01:10 IST (23:10 UTC Oct 24) is 20 real minutes.
    day = date(2026, 10, 25)
    board_utc = datetime(2026, 10, 24, 22, 50, tzinfo=timezone.utc)  # 01:50 IDT
    exit_utc = datetime(2026, 10, 24, 23, 10, tzinfo=timezone.utc)  # 01:10 IST
    rides = [
        _make_simple_ride(
            1,
            day,
            9001,
            line_number="A",
            board_at_utc=board_utc,
            exit_at_utc=exit_utc,
            board_seen_utc=board_utc,
            exit_seen_utc=exit_utc,
            board_delay=0.0,
            exit_delay=0.0,
        ),
        _make_simple_ride(
            2,
            day,
            9002,
            line_number="B",
            board_at_utc=board_utc,
            exit_at_utc=exit_utc,
            board_seen_utc=board_utc,
            exit_seen_utc=exit_utc,
            board_delay=0.0,
            exit_delay=0.0,
        ),
    ]
    res = compare_rows(
        {
            "origin": 1001,
            "destination": 2001,
            "line_keys": [9001, 9002],
            "history_from": "2026-10-25",
            "history_to": "2026-10-25",
            "weekday": "sun",
            "board_hour": 1,
            "day_offset": 0,
        },
        rides,
        _make_coverage([day], [9001, 9002]),
        today_il=DEMO_REFERENCE_TODAY,
    )
    assert res["shared_dates"] == ["2026-10-25"]
    for alt in res["alternatives"]:
        assert alt["scheduled_p50_min"] == 20.0
        assert alt["valid_pairs"] == 1


def test_friday_night_after_midnight_day_offset_isolation():
    # Friday service date 2026-12-18 with 00:30 Saturday Israel boarding -> day_offset = 1.
    friday = date(2026, 12, 18)
    sat_0030_il = datetime(2026, 12, 19, 0, 30, tzinfo=ISRAEL_TZ).astimezone(timezone.utc)
    fri_0030_il = datetime(2026, 12, 18, 0, 30, tzinfo=ISRAEL_TZ).astimezone(timezone.utc)
    rides = [
        _make_simple_ride(1, friday, 9001, board_at_utc=sat_0030_il, day_of_week=6),
        _make_simple_ride(2, friday, 9002, board_at_utc=sat_0030_il, day_of_week=6),
        _make_simple_ride(3, friday, 9001, board_at_utc=fri_0030_il, day_of_week=6),
        _make_simple_ride(4, friday, 9002, board_at_utc=fri_0030_il, day_of_week=6),
    ]
    cov = _make_coverage([friday], [9001, 9002])

    # day_offset=1 selects ONLY the 00:30 Saturday late-night Friday-service rides.
    late = compare_rows(
        {
            "origin": 1001,
            "destination": 2001,
            "line_keys": [9001, 9002],
            "history_from": "2026-12-18",
            "history_to": "2026-12-19",
            "weekday": "fri",
            "board_hour": 0,
            "day_offset": 1,
        },
        rides,
        cov,
        today_il=DEMO_REFERENCE_TODAY,
    )
    assert [a["planned"] for a in late["alternatives"]] == [1, 1]

    # day_offset=0 selects ONLY the 00:30 Friday rides, never pooling with day_offset=1.
    early = compare_rows(
        {
            "origin": 1001,
            "destination": 2001,
            "line_keys": [9001, 9002],
            "history_from": "2026-12-18",
            "history_to": "2026-12-19",
            "weekday": "fri",
            "board_hour": 0,
            "day_offset": 0,
        },
        rides,
        cov,
        today_il=DEMO_REFERENCE_TODAY,
    )
    assert [a["planned"] for a in early["alternatives"]] == [1, 1]

    # Requesting Saturday (day_of_week=7) excludes Friday-service rides even though local clock is Saturday!
    sat = compare_rows(
        {
            "origin": 1001,
            "destination": 2001,
            "line_keys": [9001, 9002],
            "history_from": "2026-12-18",
            "history_to": "2026-12-19",
            "weekday": "sat",
            "board_hour": 0,
            "day_offset": 0,
        },
        rides,
        cov,
        today_il=DEMO_REFERENCE_TODAY,
    )
    assert sat["status"] == "no_history"


def test_half_open_hour_boundaries():
    day = date(2026, 12, 15)
    rides = [
        _make_simple_ride(1, day, 9001, board_hour=7, minute=59, second=59),  # excluded
        _make_simple_ride(2, day, 9001, board_hour=8, minute=0, second=0),  # included
        _make_simple_ride(3, day, 9001, board_hour=8, minute=59, second=59),  # included
        _make_simple_ride(4, day, 9001, board_hour=9, minute=0, second=0),  # excluded
        _make_simple_ride(5, day, 9002, board_hour=8, minute=30, second=0),  # included
    ]
    res = compare_rows(
        {
            "origin": 1001,
            "destination": 2001,
            "line_keys": [9001, 9002],
            "history_from": "2026-12-15",
            "history_to": "2026-12-15",
            "weekday": "tue",
            "board_hour": 8,
        },
        rides,
        _make_coverage([day], [9001, 9002]),
        today_il=DEMO_REFERENCE_TODAY,
    )
    by_key = {a["line_key"]: a for a in res["alternatives"]}
    assert by_key[9001]["planned"] == 2
    assert by_key[9002]["planned"] == 1


# -- Nulls, Zeroes, Delay Inclusivity, Thresholds (19 vs 20) --


def test_delay_inclusivity_zero_delays_and_non_positive_segment_duration():
    days = [date(2026, 11, 3) + timedelta(days=7 * i) for i in range(4)]
    # Line 9001 tests boundary delays: -2.0 (on time), -2.01 (early/not on time), 0.0 (on time),
    # 5.0 (on time), 5.01 (late/not on time).
    delays_a = [-2.0, -2.01, 0.0, 5.0, 5.01] * 4  # 20 rides, 12 on-time
    rides = []
    rid = 1
    for i, d in enumerate(delays_a):
        day = days[i % 4]
        rides.append(
            _make_simple_ride(rid, day, 9001, minute=i % 50, board_delay=0.0, exit_delay=d)
        )
        rid += 1
        # Line 9002: all 20 matched with exit_delay=10.0 (0 on time -> score MUST be 0, NOT None!)
        rides.append(
            _make_simple_ride(rid, day, 9002, minute=i % 50, board_delay=0.0, exit_delay=10.0)
        )
        rid += 1

    # Add one ride on 9001 where exit_seen == board_seen (not a valid pair, still valid destination).
    same_ts = datetime(2026, 11, 3, 8, 55, tzinfo=ISRAEL_TZ).astimezone(timezone.utc)
    rides.append(
        _make_simple_ride(
            rid,
            days[0],
            9001,
            board_at_utc=same_ts,
            exit_at_utc=same_ts + timedelta(minutes=10),
            board_seen_utc=same_ts,
            exit_seen_utc=same_ts,
            board_delay=0.0,
            exit_delay=0.0,
        )
    )

    res = compare_rows(
        {
            "origin": 1001,
            "destination": 2001,
            "line_keys": [9001, 9002],
            "history_from": "2026-11-03",
            "history_to": "2026-11-24",
            "weekday": "tue",
            "board_hour": 8,
        },
        rides,
        _make_coverage(days, [9001, 9002]),
        today_il=DEMO_REFERENCE_TODAY,
    )
    by_key = {a["line_key"]: a for a in res["alternatives"]}
    assert by_key[9001]["valid_destination"] == 21
    assert by_key[9001]["on_time"] == 13  # 12 + the extra 0.0 delay ride
    assert by_key[9001]["valid_pairs"] == 20  # same-timestamp ride excluded from pairs
    assert by_key[9002]["on_time"] == 0
    assert by_key[9002]["score"] == 0  # measured zero must remain visible, not None!
    assert by_key[9002]["score_raw"] == 0.0


def test_zero_matched_and_zero_valid_destination_return_nulls():
    days = [date(2026, 11, 3) + timedelta(days=7 * i) for i in range(4)]
    rides = []
    rid = 1
    for i in range(20):
        day = days[i % 4]
        rides.append(
            _make_simple_ride(rid, day, 9001, is_executed=False, board_delay=None, exit_delay=None)
        )
        rid += 1
        rides.append(
            _make_simple_ride(rid, day, 9002, is_executed=True, board_delay=None, exit_delay=None)
        )
        rid += 1

    res = compare_rows(
        {
            "origin": 1001,
            "destination": 2001,
            "line_keys": [9001, 9002],
            "history_from": "2026-11-03",
            "history_to": "2026-11-24",
            "weekday": "tue",
            "board_hour": 8,
        },
        rides,
        _make_coverage(days, [9001, 9002]),
        today_il=DEMO_REFERENCE_TODAY,
    )
    by_key = {a["line_key"]: a for a in res["alternatives"]}
    assert by_key[9001]["matched"] == 0
    assert by_key[9001]["destination_coverage"] is None
    assert by_key[9001]["punctuality"] is None
    assert by_key[9001]["score"] is None
    assert by_key[9002]["matched"] == 20
    assert by_key[9002]["valid_destination"] == 0
    assert by_key[9002]["destination_coverage"] == 0.0
    assert by_key[9002]["punctuality"] is None
    assert by_key[9002]["score"] is None


def test_threshold_19_vs_20_samples():
    days = [date(2026, 11, 3) + timedelta(days=7 * i) for i in range(4)]

    def _run_with_count(n_a: int, n_b: int):
        rides = []
        rid = 1
        for i in range(n_a):
            rides.append(_make_simple_ride(rid, days[i % 4], 9001, minute=i % 50, exit_delay=1.0))
            rid += 1
        for i in range(n_b):
            rides.append(_make_simple_ride(rid, days[i % 4], 9002, minute=i % 50, exit_delay=2.0))
            rid += 1
        return compare_rows(
            {
                "origin": 1001,
                "destination": 2001,
                "line_keys": [9001, 9002],
                "history_from": "2026-11-03",
                "history_to": "2026-11-24",
                "weekday": "tue",
                "board_hour": 8,
            },
            rides,
            _make_coverage(days, [9001, 9002]),
            today_il=DEMO_REFERENCE_TODAY,
        )

    res_19 = _run_with_count(19, 20)
    assert res_19["status"] == "insufficient_evidence"
    assert res_19["winner_line_key"] is None
    by_key = {a["line_key"]: a for a in res_19["alternatives"]}
    assert by_key[9001]["score"] is None
    assert by_key[9001]["p50_min"] is None
    assert by_key[9002]["score"] == 100
    assert by_key[9002]["p50_min"] == 17.0

    res_20 = _run_with_count(20, 20)
    assert res_20["status"] == "ok"
    assert res_20["winner_line_key"] == 9001  # equal score 100, 9001 has lower P90 (16 vs 17)


# -- Coverage Isolation, Missing Days, Ties, Order Independence --


def test_coverage_input_not_mutated_and_per_line_outage_isolated():
    days = [date(2026, 11, 3) + timedelta(days=7 * i) for i in range(5)]
    rides = []
    rid = 1
    for i in range(25):
        day = days[i % 5]
        rides.append(_make_simple_ride(rid, day, 9001, minute=i % 50, exit_delay=1.0))
        rid += 1
        if day != days[4]:  # Line 9002 misses the 5th day completely
            rides.append(_make_simple_ride(rid, day, 9002, minute=i % 50, exit_delay=1.0))
            rid += 1

    # Line 9001 has a feed outage on day 0 (5% vs 60%), while 9002 has 60% on all 5 days.
    coverage = _make_coverage(days, [9001, 9002], pct=60.0)
    coverage[0]["stop_coverage_pct"] = 5.0
    snapshot_before = copy.deepcopy(coverage)

    res = compare_rows(
        {
            "origin": 1001,
            "destination": 2001,
            "line_keys": [9001, 9002],
            "history_from": "2026-11-03",
            "history_to": "2026-12-01",
            "weekday": "tue",
            "board_hour": 8,
        },
        rides,
        coverage,
        today_il=DEMO_REFERENCE_TODAY,
    )
    # Coverage rows passed in must never be mutated.
    assert coverage == snapshot_before
    # Day 0 excluded for 9001 incomplete coverage; Day 4 excluded for 9002 missing service -> 3 shared days!
    assert len(res["shared_dates"]) == 3
    assert res["status"] == "insufficient_evidence"
    excluded = {e["date"]: e for e in res["excluded_dates"]}
    assert excluded[days[0].isoformat()]["reasons"] == ["incomplete_coverage"]
    assert excluded[days[0].isoformat()]["incomplete_line_keys"] == [9001]
    assert excluded[days[4].isoformat()]["reasons"] == ["missing_service"]
    assert excluded[days[4].isoformat()]["missing_line_keys"] == [9002]
    # Per-line availability stays distinct from shared_dates.
    by_key = {a["line_key"]: a for a in res["alternatives"]}
    assert by_key[9001]["available_dates_count"] == 5
    assert by_key[9002]["available_dates_count"] == 4


def test_tie_and_order_independence():
    days = [date(2026, 11, 3) + timedelta(days=7 * i) for i in range(4)]
    rides = []
    rid = 1
    for i in range(20):
        day = days[i % 4]
        rides.append(_make_simple_ride(rid, day, 9002, minute=i % 50, exit_delay=2.0))
        rid += 1
        rides.append(_make_simple_ride(rid, day, 9001, minute=i % 50, exit_delay=2.0))
        rid += 1
    cov = _make_coverage(days, [9001, 9002])

    res_ab = compare_rows(
        {
            "origin": 1001,
            "destination": 2001,
            "line_keys": [9001, 9002],
            "history_from": "2026-11-03",
            "history_to": "2026-11-24",
            "weekday": "tue",
            "board_hour": 8,
        },
        rides,
        cov,
        today_il=DEMO_REFERENCE_TODAY,
    )
    assert res_ab["status"] == "tie"
    assert res_ab["winner_line_key"] is None
    assert [a["line_key"] for a in res_ab["alternatives"]] == [9001, 9002]

    # Complete fixture order independence: swapping line_keys and reversing rides/coverage yields identical output.
    req, c_rides, c_cov, _ = build_complete_fixture()
    res1 = compare_rows(req, c_rides, c_cov, today_il=DEMO_REFERENCE_TODAY)
    res2 = compare_rows(
        {**req, "line_keys": [9002, 9001]},
        list(reversed(c_rides)),
        list(reversed(c_cov)),
        today_il=DEMO_REFERENCE_TODAY,
    )
    assert res1["status"] == res2["status"]
    assert res1["winner_line_key"] == res2["winner_line_key"]
    assert res1["alternatives"] == res2["alternatives"]
    assert res1["tradeoff"] == res2["tradeoff"]
    assert res1["shared_dates"] == res2["shared_dates"]


# -- Loops, Reversed Stops, Variants, Discovery --


def test_loops_reversed_stops_and_variant_discovery():
    day = date(2026, 12, 15)
    rides = [
        # Reversed stop order (board_seq > exit_seq) -> ignored
        _make_simple_ride(1, day, 9001, board_seq=10, exit_seq=4),
        # Ambiguous loop (pair_count=2) -> excluded and reported
        _make_simple_ride(2, day, 9001, board_seq=2, exit_seq=5, pair_count=2),
        _make_simple_ride(2, day, 9001, board_seq=2, exit_seq=12, pair_count=2),
        # Clean ride on 9001
        _make_simple_ride(3, day, 9001, board_seq=2, exit_seq=5, pair_count=1),
    ]
    cov = _make_coverage([day], [9001])

    disc = discover_candidates_from_rows(
        {
            "origin": 1001,
            "destination": 2001,
            "history_from": "2026-12-15",
            "history_to": "2026-12-15",
            "weekday": "all",
            "board_hour": 8,
        },
        rides,
        cov,
        today_il=DEMO_REFERENCE_TODAY,
    )
    assert disc["status"] == "single_option"
    assert disc["excluded_loop_rides"] == 1
    assert len(disc["candidates"]) == 1
    assert disc["candidates"][0]["raw_planned"] == 1
    assert disc["candidates"][0]["evidence"]["planned"] == 1

    # Compare without line_keys when only 1 variant exists -> single_option
    single = compare_rows(
        {
            "origin": 1001,
            "destination": 2001,
            "history_from": "2026-12-15",
            "history_to": "2026-12-15",
            "weekday": "all",
            "board_hour": 8,
        },
        rides,
        cov,
        today_il=DEMO_REFERENCE_TODAY,
    )
    assert single["status"] == "single_option"
    assert single["winner_line_key"] is None
    assert "ambiguous_loop_excluded" in single["warnings"]


# -- Request Validation --


@pytest.mark.parametrize(
    ("overrides", "expected_code"),
    [
        ({"origin": 1001, "destination": 1001}, "equal_stops"),
        ({"line_keys": [9001, 9001]}, "duplicate_line_keys"),
        ({"line_keys": [9001]}, "invalid_line_keys"),
        ({"line_keys": [9001, 9002, 9003]}, "invalid_line_keys"),
        ({"history_from": "2026-12-20", "history_to": "2026-12-13"}, "reversed_date_range"),
        ({"history_from": "2026-12-13", "history_to": None}, "incomplete_date_range"),
        ({"history_from": "2026-09-01", "history_to": "2026-12-20"}, "date_range_too_large"),
        ({"history_from": "2026-12-20", "history_to": "2026-12-27"}, "future_or_incomplete_date"),
        ({"weekday": "funday"}, "invalid_weekday"),
        ({"board_hour": 24}, "invalid_board_hour"),
        ({"board_hour": -1}, "invalid_board_hour"),
        ({"day_offset": 2}, "invalid_day_offset"),
        ({"preference": "cheapest"}, "invalid_preference"),
        ({"weather": "snowy"}, "invalid_weather"),
    ],
)
def test_request_validation_rejects_invalid_inputs(overrides, expected_code):
    base = {
        "origin": 1001,
        "destination": 2001,
        "line_keys": [9001, 9002],
        "history_from": "2026-12-13",
        "history_to": "2026-12-20",
        "weekday": "all",
        "board_hour": 8,
        "day_offset": 0,
        "preference": "reliable",
        "weather": "all",
    }
    base.update(overrides)
    with pytest.raises(ValidationError) as exc_info:
        normalize_request(base, today_il=DEMO_REFERENCE_TODAY)
    assert exc_info.value.code == expected_code


def test_default_history_window_is_84_inclusive_days():
    req = normalize_request(
        {"origin": 1001, "destination": 2001, "board_hour": 8},
        latest_service_date=date(2026, 12, 20),
        today_il=DEMO_REFERENCE_TODAY,
    )
    assert req.history_to == date(2026, 12, 20)
    assert (req.history_to - req.history_from).days + 1 == 84


# -- Single-Line History (telegram-bot.md Section 5) --


def test_single_line_history_pilot_and_thresholds():
    req, row, info = build_line_history_pilot_fixture()
    pilot = evaluate_line_history(req, row, line_info=info, today_il=DEMO_REFERENCE_TODAY)
    assert pilot["status"] == "insufficient_evidence"
    assert pilot["time_basis"] == "route_departure"
    assert pilot["planned"] == 10
    assert pilot["matched"] == 8
    assert pilot["unmatched"] == 2
    assert pilot["unmatched_pct"] == 20.0
    assert pilot["service_days"] == 2
    assert pilot["duration_samples"] == 8
    assert pilot["rating_eligible"] is False
    assert pilot["duration_eligible"] is False
    assert pilot["match_rate"] is None
    assert pilot["p50_min"] is None
    assert pilot["p90_min"] is None
    assert "too_few_dates" in pilot["reasons"]
    assert "too_few_planned" in pilot["reasons"]

    # Zero planned rides -> no_history
    empty = evaluate_line_history(
        req, {"planned": 0}, line_info=info, today_il=DEMO_REFERENCE_TODAY
    )
    assert empty["status"] == "no_history"
    assert empty["unmatched_pct"] is None

    # Sufficient sample -> rating + P50/P90 returned
    full = evaluate_line_history(
        req,
        {
            "planned": 24,
            "matched": 21,
            "service_days": 4,
            "duration_samples": 20,
            "duration_days": 4,
            "duration_minutes": [95.5, 103.9],
            "last_service_date": date(2026, 12, 20),
        },
        line_info=info,
        today_il=DEMO_REFERENCE_TODAY,
    )
    assert full["status"] == "ok"
    assert full["rating_eligible"] is True
    assert full["duration_eligible"] is True
    assert full["match_rate_pct"] == 87.5
    assert full["unmatched_pct"] == 12.5
    assert full["p50_min"] == 95.5
    assert full["p90_min"] == 103.9


# -- Demo Gating, Offline Guarantee & DB Wrapper Snapshot --


def test_run_example_never_touches_database_and_demo_flag(monkeypatch):
    def fail_db(*_args, **_kwargs):
        raise AssertionError("Demo fixture must never access the database")

    monkeypatch.setattr(data, "query_rows", fail_db)
    monkeypatch.setattr(data, "read_snapshot", fail_db)

    res = run_example("complete")
    assert res["winner_line_key"] == 9001

    with pytest.raises(ValueError):
        run_example("does_not_exist")

    monkeypatch.delenv("COMPARE_DEMO_ENABLED", raising=False)
    assert is_demo_enabled() is False
    monkeypatch.setenv("COMPARE_DEMO_ENABLED", "true")
    assert is_demo_enabled() is True


def test_compare_and_line_history_db_wrappers_use_single_snapshot(monkeypatch):
    req, rides, coverage, _ = build_complete_fixture()
    sentinel_conn = object()
    seen_conns = []

    @contextmanager
    def fake_snapshot():
        yield sentinel_conn

    monkeypatch.setattr(data, "read_snapshot", fake_snapshot)
    monkeypatch.setattr(
        data,
        "fetch_latest_completed_service_date",
        lambda conn=None: (seen_conns.append(conn), date(2026, 12, 1))[1],
    )
    monkeypatch.setattr(
        data,
        "fetch_pair_rides",
        lambda *_a, conn=None, **_kw: (seen_conns.append(conn), rides)[1],
    )
    monkeypatch.setattr(
        data,
        "fetch_line_coverage",
        lambda *_a, conn=None, **_kw: (seen_conns.append(conn), coverage)[1],
    )
    monkeypatch.setattr(
        data,
        "fetch_weather_hours",
        lambda *_a, conn=None, **_kw: (seen_conns.append(conn), None)[1],
    )

    res = comparison.compare(req)
    assert res["source"] == "warehouse"
    assert res["winner_line_key"] == 9001
    assert seen_conns == [sentinel_conn, sentinel_conn, sentinel_conn, sentinel_conn]

    # Single-line history DB wrapper uses the same snapshot pattern.
    h_req, h_row, h_info = build_line_history_pilot_fixture()
    monkeypatch.setattr(data, "fetch_line_history", lambda *_a, conn=None, **_kw: h_row)
    monkeypatch.setattr(data, "fetch_line_info", lambda *_a, conn=None, **_kw: h_info)
    h_res = comparison.line_history(h_req)
    assert h_res["status"] == "insufficient_evidence"
    assert h_res["line"]["line_number"] == "71"
    assert comparison_examples.DEMO_STOPS[21472]["city"] == "Tel Aviv"
