"""Shared route comparison, ranking, weather breakdown, and single-line history logic.

Pure calculation functions (`compare_rows`, `discover_candidates_from_rows`,
`evaluate_line_history`) use only the Python standard library so tests, Streamlit,
and FastAPI evaluate identical rules with zero UI or web-framework dependencies.
Thin database entry points (`compare`, `discover_candidates`, `line_history`) read
from `dashboard.data` inside a single read-only REPEATABLE READ snapshot.
"""

from __future__ import annotations

import math
import os
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from fractions import Fraction
from zoneinfo import ZoneInfo

from dashboard.coverage import mask_incomplete_stop_days

TIMEZONE_NAME = "Asia/Jerusalem"
ISRAEL_TZ = ZoneInfo(TIMEZONE_NAME)

MAX_HISTORY_DAYS = 84
DEFAULT_HISTORY_DAYS = max(1, min(MAX_HISTORY_DAYS, int(os.getenv("COMPARE_HISTORY_DAYS", "84"))))

MIN_SHARED_DATES = 4
MIN_PLANNED = 20
MIN_VALID_DESTINATION = 20
MIN_DESTINATION_COVERAGE = 0.30
MIN_VALID_PAIRS = 20
MIN_PAIR_COVERAGE = 0.30
MIN_DELAY_SAMPLES = 20
MIN_DELAY_COVERAGE = 0.30
MIN_DURATION_SAMPLES = 20
MIN_DURATION_DAYS = 4

ON_TIME_MIN_DELAY = -2.0
ON_TIME_MAX_DELAY = 5.0
WET_THRESHOLD_MM = 0.1
STALE_HISTORY_DAYS = 2

VALID_WEEKDAYS = ("sun", "mon", "tue", "wed", "thu", "fri", "sat", "all")
WEEKDAY_TO_DOW = {
    "sun": 1,
    "mon": 2,
    "tue": 3,
    "wed": 4,
    "thu": 5,
    "fri": 6,
    "sat": 7,
}
VALID_PREFERENCES = ("reliable", "fastest")
VALID_WEATHER = ("all", "wet", "dry")

THRESHOLDS = {
    "min_shared_dates": MIN_SHARED_DATES,
    "min_planned": MIN_PLANNED,
    "min_valid_destination": MIN_VALID_DESTINATION,
    "min_destination_coverage": MIN_DESTINATION_COVERAGE,
    "min_valid_pairs": MIN_VALID_PAIRS,
    "min_pair_coverage": MIN_PAIR_COVERAGE,
    "min_delay_samples": MIN_DELAY_SAMPLES,
    "min_delay_coverage": MIN_DELAY_COVERAGE,
    "on_time_min_delay_min": ON_TIME_MIN_DELAY,
    "on_time_max_delay_min": ON_TIME_MAX_DELAY,
    "wet_threshold_mm": WET_THRESHOLD_MM,
    "max_history_days": MAX_HISTORY_DAYS,
}

WEATHER_ATTRIBUTION = {
    "provider": "Open-Meteo",
    "url": "https://open-meteo.com/",
    "license": "CC BY 4.0",
    "license_url": "https://creativecommons.org/licenses/by/4.0/",
    "note": "Hourly precipitation is grouped into dry (< 0.1 mm) and wet (>= 0.1 mm) categories.",
}

_REASON_ORDER = (
    "no_history",
    "single_option",
    "ambiguous_variant",
    "ambiguous_loop",
    "multiple_variants",
    "weather_unavailable",
    "too_few_wet_dates",
    "too_few_dry_dates",
    "too_few_dates",
    "too_few_planned",
    "too_few_destination_samples",
    "low_destination_coverage",
    "too_few_paired_samples",
    "too_few_pair_dates",
    "low_pair_coverage",
    "too_few_duration_samples",
    "too_few_duration_days",
)


class ValidationError(ValueError):
    """Raised when a comparison or single-line history request is invalid."""

    def __init__(self, message: str, *, field: str | None = None, code: str = "invalid_value"):
        super().__init__(message)
        self.field = field
        self.code = code


@dataclass(frozen=True)
class ComparisonRequest:
    """Validated, normalized parameters for a historical stop-pair comparison."""

    origin: int
    destination: int
    history_from: date
    history_to: date
    weekday: str = "all"
    board_hour: int = 8
    day_offset: int = 0
    preference: str = "reliable"
    weather: str = "all"
    line_keys: tuple[int, ...] | None = None
    operator_key: int | None = None

    def to_dict(self) -> dict:
        return {
            "origin": self.origin,
            "destination": self.destination,
            "line_keys": list(self.line_keys) if self.line_keys is not None else None,
            "operator_key": self.operator_key,
            "history_from": self.history_from.isoformat(),
            "history_to": self.history_to.isoformat(),
            "weekday": self.weekday,
            "board_hour": self.board_hour,
            "day_offset": self.day_offset,
            "preference": self.preference,
            "weather": self.weather,
        }


@dataclass(frozen=True)
class LineHistoryRequest:
    """Validated, normalized parameters for full-route single-line history."""

    line_key: int
    operator_key: int
    history_from: date
    history_to: date
    weekday: str
    departure_hour: int

    def to_dict(self) -> dict:
        return {
            "line_key": self.line_key,
            "operator_key": self.operator_key,
            "history_from": self.history_from.isoformat(),
            "history_to": self.history_to.isoformat(),
            "weekday": self.weekday,
            "departure_hour": self.departure_hour,
        }


# -- Primitive Helpers --


def _require_int(value, field: str, *, min_value: int | None = None, max_value: int | None = None):
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValidationError(f"{field} must be an integer", field=field, code=f"invalid_{field}")
    if min_value is not None and value < min_value:
        raise ValidationError(
            f"{field} must be at least {min_value}", field=field, code=f"invalid_{field}"
        )
    if max_value is not None and value > max_value:
        raise ValidationError(
            f"{field} must be at most {max_value}", field=field, code=f"invalid_{field}"
        )
    return value


def _parse_iso_date(value, field: str) -> date:
    if isinstance(value, datetime):
        raise ValidationError(
            f"{field} must be a date (YYYY-MM-DD)", field=field, code="invalid_date"
        )
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip())
        except ValueError as exc:
            raise ValidationError(
                f"{field} must be an ISO date (YYYY-MM-DD)", field=field, code="invalid_date"
            ) from exc
    raise ValidationError(
        f"{field} must be an ISO date (YYYY-MM-DD)", field=field, code="invalid_date"
    )


def _resolve_history_bounds(
    raw_from,
    raw_to,
    *,
    latest_service_date: date | None = None,
    today_il: date | None = None,
) -> tuple[date, date, date]:
    """Validate and resolve inclusive history date bounds plus effective Israel 'today'."""
    real_today = datetime.now(ISRAEL_TZ).date()
    effective_today = today_il if today_il is not None else real_today

    # Allow replay/fixture dates when a snapshot's latest_service_date is ahead of system clock.
    max_completed = effective_today - timedelta(days=1)
    if today_il is None and latest_service_date is not None and latest_service_date > max_completed:
        max_completed = latest_service_date

    if (raw_from is None) != (raw_to is None):
        missing = "history_to" if raw_to is None else "history_from"
        raise ValidationError(
            "Provide both history_from and history_to, or neither",
            field=missing,
            code="incomplete_date_range",
        )

    if raw_from is None and raw_to is None:
        end_date = latest_service_date if latest_service_date is not None else max_completed
        if end_date > max_completed:
            end_date = max_completed
        start_date = end_date - timedelta(days=DEFAULT_HISTORY_DAYS - 1)
        return start_date, end_date, effective_today

    start_date = _parse_iso_date(raw_from, "history_from")
    end_date = _parse_iso_date(raw_to, "history_to")

    if start_date > end_date:
        raise ValidationError(
            "history_from must not be after history_to",
            field="history_from",
            code="reversed_date_range",
        )
    if end_date > max_completed:
        raise ValidationError(
            "history_to must be a completed service date before today in Israel",
            field="history_to",
            code="future_or_incomplete_date",
        )
    span_days = (end_date - start_date).days + 1
    if span_days > MAX_HISTORY_DAYS:
        raise ValidationError(
            f"Date range cannot exceed {MAX_HISTORY_DAYS} calendar days",
            field="history_from",
            code="date_range_too_large",
        )
    return start_date, end_date, effective_today


def normalize_request(
    request: ComparisonRequest | dict,
    *,
    latest_service_date: date | None = None,
    today_il: date | None = None,
    require_line_keys: bool = False,
) -> ComparisonRequest:
    """Validate and normalize a stop-pair comparison request."""
    raw = request.to_dict() if isinstance(request, ComparisonRequest) else dict(request)

    origin = _require_int(raw.get("origin"), "origin", min_value=1)
    destination = _require_int(raw.get("destination"), "destination", min_value=1)
    if origin == destination:
        raise ValidationError(
            "origin and destination must be different stops",
            field="destination",
            code="equal_stops",
        )

    raw_line_keys = raw.get("line_keys")
    line_keys: tuple[int, ...] | None = None
    if raw_line_keys is not None:
        if isinstance(raw_line_keys, (str, bytes)) or not isinstance(raw_line_keys, (list, tuple)):
            raise ValidationError(
                "line_keys must be a list of two distinct integers",
                field="line_keys",
                code="invalid_line_keys",
            )
        parsed_keys = [_require_int(k, "line_keys", min_value=1) for k in raw_line_keys]
        if len(set(parsed_keys)) != len(parsed_keys):
            raise ValidationError(
                "line_keys must not contain duplicate line keys",
                field="line_keys",
                code="duplicate_line_keys",
            )
        if len(parsed_keys) != 2:
            raise ValidationError(
                "Exactly two distinct line_keys are required",
                field="line_keys",
                code="invalid_line_keys",
            )
        line_keys = tuple(parsed_keys)
    elif require_line_keys:
        raise ValidationError(
            "Exactly two distinct line_keys are required for comparison",
            field="line_keys",
            code="missing_line_keys",
        )

    raw_operator = raw.get("operator_key")
    operator_key = (
        None if raw_operator is None else _require_int(raw_operator, "operator_key", min_value=1)
    )

    weekday = str(raw.get("weekday", "all")).strip().lower()
    if weekday not in VALID_WEEKDAYS:
        raise ValidationError(
            f"weekday must be one of {', '.join(VALID_WEEKDAYS)}",
            field="weekday",
            code="invalid_weekday",
        )

    if "board_hour" not in raw or raw.get("board_hour") is None:
        raise ValidationError(
            "board_hour is required (0-23)", field="board_hour", code="invalid_board_hour"
        )
    board_hour = _require_int(raw.get("board_hour"), "board_hour", min_value=0, max_value=23)

    day_offset = _require_int(raw.get("day_offset", 0), "day_offset", min_value=0, max_value=1)

    preference = str(raw.get("preference", "reliable")).strip().lower()
    if preference not in VALID_PREFERENCES:
        raise ValidationError(
            f"preference must be one of {', '.join(VALID_PREFERENCES)}",
            field="preference",
            code="invalid_preference",
        )

    weather = str(raw.get("weather", "all")).strip().lower()
    if weather not in VALID_WEATHER:
        raise ValidationError(
            f"weather must be one of {', '.join(VALID_WEATHER)}",
            field="weather",
            code="invalid_weather",
        )

    history_from, history_to, _ = _resolve_history_bounds(
        raw.get("history_from"),
        raw.get("history_to"),
        latest_service_date=latest_service_date,
        today_il=today_il,
    )

    return ComparisonRequest(
        origin=origin,
        destination=destination,
        history_from=history_from,
        history_to=history_to,
        weekday=weekday,
        board_hour=board_hour,
        day_offset=day_offset,
        preference=preference,
        weather=weather,
        line_keys=line_keys,
        operator_key=operator_key,
    )


def normalize_line_history_request(
    request: LineHistoryRequest | dict,
    *,
    latest_service_date: date | None = None,
    today_il: date | None = None,
) -> LineHistoryRequest:
    """Validate and normalize a full-route single-line history request."""
    raw = request.to_dict() if isinstance(request, LineHistoryRequest) else dict(request)

    line_key = _require_int(raw.get("line_key"), "line_key", min_value=1)
    operator_key = _require_int(raw.get("operator_key"), "operator_key", min_value=1)

    weekday = str(raw.get("weekday", "all")).strip().lower()
    if weekday not in VALID_WEEKDAYS:
        raise ValidationError(
            f"weekday must be one of {', '.join(VALID_WEEKDAYS)}",
            field="weekday",
            code="invalid_weekday",
        )

    if "departure_hour" not in raw or raw.get("departure_hour") is None:
        raise ValidationError(
            "departure_hour is required (0-23)",
            field="departure_hour",
            code="invalid_departure_hour",
        )
    departure_hour = _require_int(
        raw.get("departure_hour"), "departure_hour", min_value=0, max_value=23
    )

    history_from, history_to, _ = _resolve_history_bounds(
        raw.get("history_from"),
        raw.get("history_to"),
        latest_service_date=latest_service_date,
        today_il=today_il,
    )

    return LineHistoryRequest(
        line_key=line_key,
        operator_key=operator_key,
        history_from=history_from,
        history_to=history_to,
        weekday=weekday,
        departure_hour=departure_hour,
    )


def round_half_up(value: Decimal | float | int) -> int:
    """Round a number to the nearest integer using decimal half-up rounding."""
    dec = value if isinstance(value, Decimal) else Decimal(str(value))
    return int(dec.quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def percentile_cont(values: list[float], p: float) -> float | None:
    """Linear-interpolation percentile matching PostgreSQL `percentile_cont(p)`."""
    if not values:
        return None
    ordered = sorted(float(v) for v in values)
    if len(ordered) == 1:
        return ordered[0]
    idx = Decimal(len(ordered) - 1) * Decimal(str(p))
    lo = int(idx)
    hi = math.ceil(idx)
    if lo == hi:
        return ordered[lo]
    frac = idx - Decimal(lo)
    val = Decimal(str(ordered[lo])) + frac * (Decimal(str(ordered[hi])) - Decimal(str(ordered[lo])))
    return float(val)


def classify_precipitation(precipitation_mm) -> str:
    """Classify hourly precipitation (mm) into 'dry', 'wet', or 'unknown'."""
    val = _to_finite_float(precipitation_mm)
    if val is None or val < 0:
        return "unknown"
    return "wet" if val >= WET_THRESHOLD_MM else "dry"


def _to_finite_float(value) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        num = float(value)
    except (TypeError, ValueError):
        return None
    return num if math.isfinite(num) else None


def _to_utc_datetime(value) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, str):
        text = value.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        value = datetime.fromisoformat(text)
    if not isinstance(value, datetime):
        return None
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _parse_row_date(row: dict) -> date:
    full_date = row.get("full_date")
    if isinstance(full_date, date) and not isinstance(full_date, datetime):
        return full_date
    if isinstance(full_date, str):
        return date.fromisoformat(full_date.strip())
    date_key = int(row["date_key"])
    return date(date_key // 10000, (date_key // 100) % 100, date_key % 100)


def _israel_day_of_week(service_date: date) -> int:
    """Return Israel weekday numbering (Sunday = 1 .. Saturday = 7)."""
    return ((service_date.weekday() + 1) % 7) + 1


def _order_reasons(reasons: set[str] | list[str]) -> list[str]:
    seen = set(reasons)
    ordered = [code for code in _REASON_ORDER if code in seen]
    extras = sorted(seen - set(ordered))
    return ordered + extras


def _build_complete_dates_by_variant(coverage_rows: list[dict]) -> dict[tuple[int, int], set[date]]:
    """Compute complete stop-coverage dates per `(operator_key, line_key)` across ALL dates."""
    grouped: dict[tuple[int, int], list[dict]] = {}
    for row in coverage_rows or []:
        key = (int(row["operator_key"]), int(row["line_key"]))
        grouped.setdefault(key, []).append(row)

    complete_dates: dict[tuple[int, int], set[date]] = {}
    for variant, group in grouped.items():
        masked = mask_incomplete_stop_days([dict(row) for row in group])
        complete_dates[variant] = {
            _parse_row_date(r) for r in masked if r.get("stop_data_complete")
        }
    return complete_dates


def _normalize_weather_lookup(weather) -> dict[datetime, dict] | None:
    """Normalize weather rows or mapping into `{hour_start_utc: latest_row}`."""
    if weather is None:
        return None

    rows: list[tuple[datetime, dict]] = []
    if isinstance(weather, dict):
        for raw_hour, row in weather.items():
            if not isinstance(row, dict):
                continue
            hour_dt = _to_utc_datetime(row.get("hour_start_utc") or raw_hour)
            if hour_dt is None:
                continue
            rows.append((hour_dt.replace(minute=0, second=0, microsecond=0), row))
    else:
        for row in weather:
            if not isinstance(row, dict):
                continue
            hour_dt = _to_utc_datetime(row.get("hour_start_utc"))
            if hour_dt is None:
                continue
            rows.append((hour_dt.replace(minute=0, second=0, microsecond=0), row))

    lookup: dict[datetime, dict] = {}
    for hour_dt, row in rows:
        existing = lookup.get(hour_dt)
        if existing is None:
            lookup[hour_dt] = row
            continue
        new_fetched = _to_utc_datetime(row.get("fetched_at"))
        old_fetched = _to_utc_datetime(existing.get("fetched_at"))
        if new_fetched is not None and (old_fetched is None or new_fetched > old_fetched):
            lookup[hour_dt] = row
    return lookup


def _resolve_rides(
    rides: list[dict],
    *,
    operator_key: int | None = None,
    line_keys: tuple[int, ...] | None = None,
) -> tuple[list[dict], dict[tuple[int, int], int], dict[tuple[int, int], dict]]:
    """Step 1: Filter by variant, validate stop order, exclude unresolved loops."""
    filtered: list[dict] = []
    counts_by_ride: dict[int, int] = {}
    variant_meta: dict[tuple[int, int], dict] = {}

    for row in rides or []:
        op_key = int(row["operator_key"])
        ln_key = int(row["line_key"])
        if operator_key is not None and op_key != operator_key:
            continue
        if line_keys is not None and ln_key not in line_keys:
            continue

        board_seq = row.get("board_seq")
        exit_seq = row.get("exit_seq")
        if board_seq is not None and exit_seq is not None and int(board_seq) >= int(exit_seq):
            continue

        variant = (op_key, ln_key)
        if variant not in variant_meta:
            variant_meta[variant] = {
                "line_key": ln_key,
                "operator_key": op_key,
                "line_number": str(row.get("line_number") or ""),
                "operator_name": row.get("operator_name") or "",
                "route_name": row.get("route_name") or "",
                "route_direction": row.get("route_direction"),
            }

        ride_id = int(row["gtfs_ride_id"])
        counts_by_ride[ride_id] = counts_by_ride.get(ride_id, 0) + 1
        filtered.append(row)

    resolved: list[dict] = []
    excluded_loop_ids: dict[tuple[int, int], set[int]] = {}
    seen_ride_ids: set[int] = set()

    for row in filtered:
        ride_id = int(row["gtfs_ride_id"])
        variant = (int(row["operator_key"]), int(row["line_key"]))
        pair_count = int(row.get("pair_count") or 1)
        if pair_count > 1 or counts_by_ride[ride_id] > 1:
            excluded_loop_ids.setdefault(variant, set()).add(ride_id)
            continue
        seen_ride_ids.add(ride_id)
        resolved.append(row)

    # Guarantee at most one row per planned ride after direction and loop resolution.
    assert len(seen_ride_ids) == len(resolved), "Duplicate planned ride after loop resolution"

    excluded_counts = {variant: len(ids) for variant, ids in excluded_loop_ids.items()}
    return resolved, excluded_counts, variant_meta


def _normalize_and_filter_rides(
    resolved_rides: list[dict],
    req: ComparisonRequest,
    weather_lookup: dict[datetime, dict] | None,
) -> list[dict]:
    """Step 2: Normalize timestamps to Israel time, compute day_offset, and filter cohort."""
    target_dow = WEEKDAY_TO_DOW.get(req.weekday)
    normalized: list[dict] = []

    for row in resolved_rides:
        full_date = _parse_row_date(row)
        if not (req.history_from <= full_date <= req.history_to):
            continue

        board_at_utc = _to_utc_datetime(row.get("board_at"))
        exit_at_utc = _to_utc_datetime(row.get("exit_at"))
        if board_at_utc is None or exit_at_utc is None:
            continue

        local_board = board_at_utc.astimezone(ISRAEL_TZ)
        day_offset = (local_board.date() - full_date).days
        dow = (
            int(row["day_of_week"])
            if row.get("day_of_week") is not None
            else _israel_day_of_week(full_date)
        )

        if target_dow is not None and dow != target_dow:
            continue
        if day_offset != req.day_offset:
            continue
        if local_board.hour != req.board_hour:
            continue

        hour_start_utc = board_at_utc.replace(minute=0, second=0, microsecond=0)
        weather_row = weather_lookup.get(hour_start_utc) if weather_lookup is not None else None
        precip_mm = weather_row.get("precipitation_mm") if weather_row else None
        weather_class = classify_precipitation(precip_mm)

        normalized.append(
            {
                "gtfs_ride_id": int(row["gtfs_ride_id"]),
                "variant": (int(row["operator_key"]), int(row["line_key"])),
                "line_key": int(row["line_key"]),
                "operator_key": int(row["operator_key"]),
                "full_date": full_date,
                "day_of_week": dow,
                "board_at_utc": board_at_utc,
                "exit_at_utc": exit_at_utc,
                "board_seen_utc": _to_utc_datetime(row.get("board_seen")),
                "exit_seen_utc": _to_utc_datetime(row.get("exit_seen")),
                "board_delay": _to_finite_float(row.get("board_delay")),
                "exit_delay": _to_finite_float(row.get("exit_delay")),
                "is_executed": bool(row.get("is_executed")),
                "hour_start_utc": hour_start_utc,
                "weather_class": weather_class,
                "weather_row": weather_row,
            }
        )
    return normalized


def _evaluate_alternative(
    variant: tuple[int, int],
    meta: dict,
    raw_rides: list[dict],
    retained_rides: list[dict],
    available_dates: set[date],
    complete_dates: set[date],
    shared_dates: list[date],
    excluded_loop_rides: int,
) -> tuple[dict, Fraction | None]:
    """Steps 4-6: Count clean observations, compute metrics/quantiles, and apply thresholds."""
    raw_planned = len(raw_rides)
    planned = len(retained_rides)
    matched = 0
    valid_destination = 0
    on_time = 0
    valid_origin = 0
    valid_pairs = 0

    scheduled_mins: list[float] = []
    observed_mins: list[float] = []
    origin_delays: list[float] = []
    destination_delays: list[float] = []

    destination_dates: set[date] = set()
    origin_dates: set[date] = set()
    pair_dates: set[date] = set()

    for ride in retained_rides:
        scheduled_mins.append((ride["exit_at_utc"] - ride["board_at_utc"]).total_seconds() / 60.0)
        if not ride["is_executed"]:
            continue
        matched += 1

        has_dest = ride["exit_seen_utc"] is not None and ride["exit_delay"] is not None
        has_origin = ride["board_seen_utc"] is not None and ride["board_delay"] is not None

        if has_origin:
            valid_origin += 1
            origin_delays.append(ride["board_delay"])
            origin_dates.add(ride["full_date"])

        if has_dest:
            valid_destination += 1
            destination_delays.append(ride["exit_delay"])
            destination_dates.add(ride["full_date"])
            if ON_TIME_MIN_DELAY <= ride["exit_delay"] <= ON_TIME_MAX_DELAY:
                on_time += 1

        if has_dest and has_origin and ride["exit_seen_utc"] > ride["board_seen_utc"]:
            valid_pairs += 1
            observed_mins.append(
                (ride["exit_seen_utc"] - ride["board_seen_utc"]).total_seconds() / 60.0
            )
            pair_dates.add(ride["full_date"])

    match_rate = (matched / planned) if planned > 0 else None
    destination_coverage = (valid_destination / matched) if matched > 0 else None
    punctuality = (on_time / valid_destination) if valid_destination > 0 else None
    pair_coverage = (valid_pairs / matched) if matched > 0 else None
    origin_coverage = (valid_origin / matched) if matched > 0 else None

    score_reasons: list[str] = []
    if len(shared_dates) < MIN_SHARED_DATES or len(destination_dates) < MIN_SHARED_DATES:
        score_reasons.append("too_few_dates")
    if planned < MIN_PLANNED:
        score_reasons.append("too_few_planned")
    if valid_destination < MIN_VALID_DESTINATION:
        score_reasons.append("too_few_destination_samples")
    if destination_coverage is not None and destination_coverage < MIN_DESTINATION_COVERAGE:
        score_reasons.append("low_destination_coverage")

    score_exact: Fraction | None = None
    score_raw: float | None = None
    score_display: int | None = None
    if not score_reasons and planned > 0 and valid_destination > 0:
        score_exact = Fraction(100 * matched * on_time, planned * valid_destination)
        score_dec = (Decimal(100) * Decimal(matched) * Decimal(on_time)) / (
            Decimal(planned) * Decimal(valid_destination)
        )
        score_raw = float(score_exact)
        score_display = round_half_up(score_dec)

    pair_reasons: list[str] = []
    if valid_pairs < MIN_VALID_PAIRS:
        pair_reasons.append("too_few_paired_samples")
    if len(pair_dates) < MIN_SHARED_DATES:
        pair_reasons.append(
            "too_few_dates" if len(shared_dates) < MIN_SHARED_DATES else "too_few_pair_dates"
        )
    if pair_coverage is not None and pair_coverage < MIN_PAIR_COVERAGE:
        pair_reasons.append("low_pair_coverage")

    p50_min = None if pair_reasons else percentile_cont(observed_mins, 0.50)
    p90_min = None if pair_reasons else percentile_cont(observed_mins, 0.90)

    origin_delay_ok = (
        valid_origin >= MIN_DELAY_SAMPLES
        and len(origin_dates) >= MIN_SHARED_DATES
        and origin_coverage is not None
        and origin_coverage >= MIN_DELAY_COVERAGE
    )
    origin_delay_p10_min = percentile_cont(origin_delays, 0.10) if origin_delay_ok else None

    dest_delay_ok = (
        valid_destination >= MIN_DELAY_SAMPLES
        and len(destination_dates) >= MIN_SHARED_DATES
        and destination_coverage is not None
        and destination_coverage >= MIN_DELAY_COVERAGE
    )
    destination_delay_p90_min = percentile_cont(destination_delays, 0.90) if dest_delay_ok else None

    alt = {
        "line_key": variant[1],
        "operator_key": variant[0],
        "line_number": meta.get("line_number", ""),
        "operator_name": meta.get("operator_name", ""),
        "route_name": meta.get("route_name", ""),
        "route_direction": meta.get("route_direction"),
        "raw_planned": raw_planned,
        "planned": planned,
        "matched": matched,
        "valid_destination": valid_destination,
        "on_time": on_time,
        "valid_origin": valid_origin,
        "valid_pairs": valid_pairs,
        "available_dates_count": len(available_dates),
        "complete_dates_count": len(available_dates & complete_dates),
        "shared_dates_count": len(shared_dates),
        "destination_dates_count": len(destination_dates),
        "pair_dates_count": len(pair_dates),
        "excluded_loop_rides": excluded_loop_rides,
        "match_rate": match_rate,
        "match_rate_pct": round(100.0 * match_rate, 2) if match_rate is not None else None,
        "destination_coverage": destination_coverage,
        "destination_coverage_pct": (
            round(100.0 * destination_coverage, 2) if destination_coverage is not None else None
        ),
        "punctuality": punctuality,
        "punctuality_pct": round(100.0 * punctuality, 2) if punctuality is not None else None,
        "pair_coverage": pair_coverage,
        "pair_coverage_pct": round(100.0 * pair_coverage, 2) if pair_coverage is not None else None,
        "score_raw": score_raw,
        "score": score_display,
        "scheduled_p50_min": percentile_cont(scheduled_mins, 0.50),
        "p50_min": p50_min,
        "p90_min": p90_min,
        "origin_delay_p10_min": origin_delay_p10_min,
        "destination_delay_p90_min": destination_delay_p90_min,
        "suppression_reasons": _order_reasons(set(score_reasons) | set(pair_reasons)),
        "score_reasons": _order_reasons(score_reasons),
        "pair_reasons": _order_reasons(pair_reasons),
    }
    return alt, score_exact


def _evaluate_cohort(
    variants: list[tuple[int, int]],
    variant_meta: dict[tuple[int, int], dict],
    rides: list[dict],
    complete_dates_by_variant: dict[tuple[int, int], set[date]],
    excluded_loops: dict[tuple[int, int], int],
    preference: str,
    *,
    cohort_label: str = "all",
) -> dict:
    """Run Steps 3-7 for one cohort ('all', 'dry', or 'wet') over the selected two variants."""
    rides_by_variant: dict[tuple[int, int], list[dict]] = {v: [] for v in variants}
    for ride in rides:
        if ride["variant"] in rides_by_variant:
            rides_by_variant[ride["variant"]].append(ride)

    active_dates = {v: {r["full_date"] for r in rides_by_variant[v]} for v in variants}
    eligible_dates = {
        v: active_dates[v] & complete_dates_by_variant.get(v, set()) for v in variants
    }

    if len(variants) == 2:
        v0, v1 = variants[0], variants[1]
        shared_date_objs = sorted(eligible_dates[v0] & eligible_dates[v1])
    elif len(variants) == 1:
        shared_date_objs = sorted(eligible_dates[variants[0]])
    else:
        shared_date_objs = []

    shared_date_set = set(shared_date_objs)
    all_active_dates = sorted(set().union(*active_dates.values())) if variants else []

    excluded_dates: list[dict] = []
    for day in all_active_dates:
        if day in shared_date_set:
            continue
        day_reasons: list[str] = []
        missing_lines = sorted(v[1] for v in variants if day not in active_dates[v])
        incomplete_lines = sorted(
            v[1]
            for v in variants
            if day in active_dates[v] and day not in complete_dates_by_variant.get(v, set())
        )
        if missing_lines:
            day_reasons.append("missing_service")
        if incomplete_lines:
            day_reasons.append("incomplete_coverage")
        excluded_dates.append(
            {
                "date": day.isoformat(),
                "reasons": day_reasons,
                "missing_line_keys": missing_lines,
                "incomplete_line_keys": incomplete_lines,
            }
        )

    evaluated: list[tuple[dict, Fraction | None]] = []
    for variant in variants:
        retained = [r for r in rides_by_variant[variant] if r["full_date"] in shared_date_set]
        meta = variant_meta.get(
            variant,
            {
                "line_key": variant[1],
                "operator_key": variant[0],
                "line_number": "",
                "operator_name": "",
                "route_name": "",
                "route_direction": None,
            },
        )
        alt, score_exact = _evaluate_alternative(
            variant,
            meta,
            rides_by_variant[variant],
            retained,
            active_dates[variant],
            complete_dates_by_variant.get(variant, set()),
            shared_date_objs,
            excluded_loops.get(variant, 0),
        )
        evaluated.append((alt, score_exact))

    total_raw_planned = sum(alt["raw_planned"] for alt, _ in evaluated)
    if total_raw_planned == 0:
        ordered_alts = sorted((alt for alt, _ in evaluated), key=lambda a: a["line_key"])
        reasons = ["no_history"]
        if cohort_label == "wet":
            reasons = ["too_few_wet_dates"]
        elif cohort_label == "dry":
            reasons = ["too_few_dry_dates"]
        return {
            "status": "no_history" if cohort_label == "all" else "insufficient_evidence",
            "winner_line_key": None,
            "close_margin": False,
            "tradeoff": None,
            "p90_advantage": None,
            "shared_dates": [],
            "excluded_dates": excluded_dates,
            "reasons": reasons,
            "alternatives": ordered_alts,
        }

    # Single-option case (when line_keys omitted and only 1 variant exists).
    if len(evaluated) == 1:
        only_alt = evaluated[0][0]
        reasons = _order_reasons({"single_option"} | set(only_alt["suppression_reasons"]))
        return {
            "status": "single_option",
            "winner_line_key": None,
            "close_margin": False,
            "tradeoff": None,
            "p90_advantage": None,
            "shared_dates": [d.isoformat() for d in shared_date_objs],
            "excluded_dates": excluded_dates,
            "reasons": reasons,
            "alternatives": [only_alt],
        }

    # Two-alternative ranking (Step 7) — strictly order-independent!
    def _qualifies(alt: dict) -> bool:
        return alt["score"] is not None if preference == "reliable" else alt["p50_min"] is not None

    q0, q1 = _qualifies(evaluated[0][0]), _qualifies(evaluated[1][0])
    reasons_set: set[str] = set()
    if len(shared_date_objs) < MIN_SHARED_DATES:
        if cohort_label == "wet":
            reasons_set.add("too_few_wet_dates")
        elif cohort_label == "dry":
            reasons_set.add("too_few_dry_dates")
        else:
            reasons_set.add("too_few_dates")

    if not (q0 and q1):
        for alt, _ in evaluated:
            if preference == "reliable":
                reasons_set.update(alt["score_reasons"])
            else:
                reasons_set.update(alt["pair_reasons"])
        if cohort_label in ("wet", "dry") and len(shared_date_objs) < MIN_SHARED_DATES:
            reasons_set.discard("too_few_dates")
        ordered_alts = sorted(
            (alt for alt, _ in evaluated),
            key=lambda a: (not _qualifies(a), a["line_key"]),
        )
        return {
            "status": "insufficient_evidence",
            "winner_line_key": None,
            "close_margin": False,
            "tradeoff": None,
            "p90_advantage": None,
            "shared_dates": [d.isoformat() for d in shared_date_objs],
            "excluded_dates": excluded_dates,
            "reasons": _order_reasons(reasons_set),
            "alternatives": ordered_alts,
        }

    # Both qualify for the selected preference.
    (alt_a, exact_a), (alt_b, exact_b) = sorted(evaluated, key=lambda item: item[0]["line_key"])
    cmp_result = 0  # < 0 means alt_a wins, > 0 means alt_b wins, 0 means tie

    if preference == "reliable":
        assert exact_a is not None and exact_b is not None
        if exact_a != exact_b:
            cmp_result = -1 if exact_a > exact_b else 1
        elif (
            alt_a["p90_min"] is not None
            and alt_b["p90_min"] is not None
            and alt_a["p90_min"] != alt_b["p90_min"]
        ):
            cmp_result = -1 if alt_a["p90_min"] < alt_b["p90_min"] else 1
    else:
        assert alt_a["p50_min"] is not None and alt_b["p50_min"] is not None
        if alt_a["p50_min"] != alt_b["p50_min"]:
            cmp_result = -1 if alt_a["p50_min"] < alt_b["p50_min"] else 1
        elif (
            alt_a["p90_min"] is not None
            and alt_b["p90_min"] is not None
            and alt_a["p90_min"] != alt_b["p90_min"]
        ):
            cmp_result = -1 if alt_a["p90_min"] < alt_b["p90_min"] else 1

    p90_advantage = _compute_p90_advantage(alt_a, alt_b)

    if cmp_result == 0:
        return {
            "status": "tie",
            "winner_line_key": None,
            "close_margin": False,
            "tradeoff": None,
            "p90_advantage": p90_advantage,
            "shared_dates": [d.isoformat() for d in shared_date_objs],
            "excluded_dates": excluded_dates,
            "reasons": [],
            "alternatives": [alt_a, alt_b],
        }

    winner, runner_up = (alt_a, alt_b) if cmp_result < 0 else (alt_b, alt_a)
    close_margin = preference == "reliable" and winner["score"] == runner_up["score"]
    tradeoff = _compute_tradeoff(winner, runner_up, preference)

    return {
        "status": "ok",
        "winner_line_key": winner["line_key"],
        "close_margin": close_margin,
        "tradeoff": tradeoff,
        "p90_advantage": p90_advantage,
        "shared_dates": [d.isoformat() for d in shared_date_objs],
        "excluded_dates": excluded_dates,
        "reasons": [],
        "alternatives": [winner, runner_up],
    }


def _compute_tradeoff(winner: dict, runner_up: dict, preference: str) -> dict | None:
    if preference == "reliable":
        if winner["p50_min"] is not None and runner_up["p50_min"] is not None:
            saved = winner["p50_min"] - runner_up["p50_min"]
            if saved > 0:
                rounded = round_half_up(saved)
                if rounded > 0:
                    return {
                        "code": "faster_typical",
                        "line_key": runner_up["line_key"],
                        "minutes": rounded,
                        "minutes_exact": round(saved, 2),
                    }
    else:
        if winner["score_raw"] is not None and runner_up["score_raw"] is not None:
            points_exact = runner_up["score_raw"] - winner["score_raw"]
            if points_exact > 0:
                points = int(runner_up["score"] - winner["score"])
                return {
                    "code": "more_consistent",
                    "line_key": runner_up["line_key"],
                    "points": points,
                    "points_exact": round(points_exact, 2),
                }
    return None


def _compute_p90_advantage(alt_a: dict, alt_b: dict) -> dict | None:
    if alt_a["p90_min"] is None or alt_b["p90_min"] is None:
        return None
    diff = abs(alt_a["p90_min"] - alt_b["p90_min"])
    rounded = round_half_up(diff)
    if rounded <= 0:
        return None
    better = alt_a if alt_a["p90_min"] < alt_b["p90_min"] else alt_b
    return {
        "line_key": better["line_key"],
        "minutes": rounded,
        "minutes_exact": round(diff, 2),
    }


def _build_freshness(
    req: ComparisonRequest | LineHistoryRequest,
    latest_service_date: date | None,
    effective_today: date,
) -> dict:
    ref_date = latest_service_date
    age_days = (effective_today - ref_date).days if ref_date is not None else None
    is_stale = (age_days is not None and age_days > STALE_HISTORY_DAYS) or (
        effective_today - req.history_to
    ).days > STALE_HISTORY_DAYS
    return {
        "latest_service_date": ref_date.isoformat() if ref_date is not None else None,
        "as_of_date": effective_today.isoformat(),
        "age_days": age_days,
        "is_stale": is_stale,
    }


def _build_weather_breakdown(
    variants: list[tuple[int, int]],
    variant_meta: dict[tuple[int, int], dict],
    normalized_rides: list[dict],
    complete_dates_by_variant: dict[tuple[int, int], set[date]],
    excluded_loops: dict[tuple[int, int], int],
    preference: str,
    weather_lookup: dict[datetime, dict] | None,
) -> dict:
    """Step 8: Independently recompute dry/wet cohorts and report weather coverage."""
    selected_rides = [r for r in normalized_rides if r["variant"] in set(variants)]
    total_rides = len(selected_rides)
    matched_rides = sum(1 for r in selected_rides if r["weather_class"] in ("dry", "wet"))

    fetched_times: list[datetime] = []
    source_kinds: set[str] = set()
    for ride in selected_rides:
        wrow = ride.get("weather_row")
        if wrow and ride["weather_class"] in ("dry", "wet"):
            fetched = _to_utc_datetime(wrow.get("fetched_at"))
            if fetched is not None:
                fetched_times.append(fetched)
            if wrow.get("source_kind"):
                source_kinds.add(str(wrow["source_kind"]))

    if weather_lookup is None or matched_rides == 0:
        weather_status = "unavailable"
    elif matched_rides == total_rides:
        weather_status = "complete"
    else:
        weather_status = "partial"

    dry_rides = [r for r in selected_rides if r["weather_class"] == "dry"]
    wet_rides = [r for r in selected_rides if r["weather_class"] == "wet"]

    dry_result = _evaluate_cohort(
        variants,
        variant_meta,
        dry_rides,
        complete_dates_by_variant,
        excluded_loops,
        preference,
        cohort_label="dry",
    )
    wet_result = _evaluate_cohort(
        variants,
        variant_meta,
        wet_rides,
        complete_dates_by_variant,
        excluded_loops,
        preference,
        cohort_label="wet",
    )

    if weather_status == "unavailable":
        dry_result["reasons"] = ["weather_unavailable"]
        wet_result["reasons"] = ["weather_unavailable"]

    dry_by_line = {alt["line_key"]: alt for alt in dry_result["alternatives"]}
    wet_by_line = {alt["line_key"]: alt for alt in wet_result["alternatives"]}
    by_line: list[dict] = []
    for variant in sorted(variants, key=lambda v: v[1]):
        ln_key = variant[1]
        d_alt = dry_by_line.get(ln_key, {})
        w_alt = wet_by_line.get(ln_key, {})
        dry_p90 = d_alt.get("p90_min")
        wet_p90 = w_alt.get("p90_min")
        p90_diff = (
            round(wet_p90 - dry_p90, 2) if dry_p90 is not None and wet_p90 is not None else None
        )
        by_line.append(
            {
                "line_key": ln_key,
                "line_number": variant_meta.get(variant, {}).get("line_number", ""),
                "dry_p90_min": dry_p90,
                "wet_p90_min": wet_p90,
                "p90_diff_min": p90_diff,
                "dry_pairs": d_alt.get("valid_pairs", 0),
                "wet_pairs": w_alt.get("valid_pairs", 0),
                "dry_dates": len(dry_result["shared_dates"]),
                "wet_dates": len(wet_result["shared_dates"]),
            }
        )

    match_rate = (matched_rides / total_rides) if total_rides > 0 else None
    return {
        "weather_status": weather_status,
        "source_kind": sorted(source_kinds)[0]
        if len(source_kinds) == 1
        else ("mixed" if len(source_kinds) > 1 else None),
        "last_fetched_at": max(fetched_times).isoformat() if fetched_times else None,
        "matched_rides": matched_rides,
        "total_rides": total_rides,
        "weather_match_rate": match_rate,
        "weather_match_rate_pct": round(100.0 * match_rate, 2) if match_rate is not None else None,
        "groups": {
            "dry": dry_result,
            "wet": wet_result,
        },
        "by_line": by_line,
        "attribution": WEATHER_ATTRIBUTION,
    }


def _select_variants(
    req: ComparisonRequest,
    variant_meta: dict[tuple[int, int], dict],
    excluded_loops: dict[tuple[int, int], int],
    resolved_rides: list[dict],
) -> tuple[str | None, list[tuple[int, int]], list[str]]:
    """Determine which `(operator_key, line_key)` variants to compare, or report ambiguity."""
    active_variants = sorted(
        {(int(r["operator_key"]), int(r["line_key"])) for r in resolved_rides},
        key=lambda v: (v[1], v[0]),
    )

    if req.line_keys is not None:
        selected: list[tuple[int, int]] = []
        for ln_key in sorted(req.line_keys):
            matches = [v for v in active_variants if v[1] == ln_key]
            if len(matches) > 1:
                return (
                    "choose_variant",
                    sorted(variant_meta.keys(), key=lambda v: (v[1], v[0])),
                    ["ambiguous_variant"],
                )
            if len(matches) == 1:
                selected.append(matches[0])
            else:
                meta_matches = [v for v in variant_meta if v[1] == ln_key]
                if len(meta_matches) == 1:
                    selected.append(meta_matches[0])
                else:
                    op_key = req.operator_key if req.operator_key is not None else 0
                    selected.append((op_key, ln_key))

        # If every ride for a requested line was an ambiguous loop and none survived:
        all_excluded = not resolved_rides and any(excluded_loops.get(v, 0) > 0 for v in selected)
        if all_excluded:
            return "choose_variant", selected, ["ambiguous_loop"]
        return None, selected, []

    # No explicit line_keys -> discover from resolved rides.
    if not active_variants:
        if excluded_loops:
            return (
                "choose_variant",
                sorted(excluded_loops.keys(), key=lambda v: (v[1], v[0])),
                ["ambiguous_loop"],
            )
        return "no_history", [], ["no_history"]
    if len(active_variants) > 2:
        return "choose_variant", active_variants, ["multiple_variants"]
    return None, active_variants, []


def compare_rows(
    request: ComparisonRequest | dict,
    rides: list[dict],
    coverage: list[dict],
    weather=None,
    *,
    source: str = "warehouse",
    fixture: str | None = None,
    latest_service_date: date | None = None,
    today_il: date | None = None,
) -> dict:
    """Run the complete route comparison calculation over pre-loaded rows (pure, offline)."""
    req = normalize_request(
        request,
        latest_service_date=latest_service_date,
        today_il=today_il,
        require_line_keys=False,
    )
    effective_today = today_il if today_il is not None else datetime.now(ISRAEL_TZ).date()

    # Step 1: Resolve direction and loops.
    resolved_rides, excluded_loops, variant_meta = _resolve_rides(
        rides,
        operator_key=req.operator_key,
        line_keys=req.line_keys,
    )

    # Infer latest_service_date from rides if caller did not pass one.
    inferred_latest = latest_service_date
    if inferred_latest is None and resolved_rides:
        inferred_latest = max(_parse_row_date(r) for r in resolved_rides)

    freshness = _build_freshness(req, inferred_latest, effective_today)
    warnings: list[str] = []
    if freshness["is_stale"]:
        warnings.append("stale_history")
    total_excluded_loops = sum(excluded_loops.values())
    if total_excluded_loops > 0:
        warnings.append("ambiguous_loop_excluded")

    # Step 3 (first half): Line coverage over ALL dates before time filtering.
    complete_dates_by_variant = _build_complete_dates_by_variant(coverage)

    # Step 2: Normalize time and filter to weekday/day_offset/board_hour.
    weather_lookup = _normalize_weather_lookup(weather)
    normalized_rides = _normalize_and_filter_rides(resolved_rides, req, weather_lookup)

    early_status, variants, early_reasons = _select_variants(
        req, variant_meta, excluded_loops, resolved_rides
    )

    if early_status in ("choose_variant", "no_history"):
        candidates = [
            {
                **variant_meta.get(
                    v,
                    {
                        "line_key": v[1],
                        "operator_key": v[0],
                        "line_number": "",
                        "operator_name": "",
                        "route_name": "",
                        "route_direction": None,
                    },
                ),
                "raw_planned": sum(1 for r in normalized_rides if r["variant"] == v),
                "excluded_loop_rides": excluded_loops.get(v, 0),
            }
            for v in variants
        ]
        return {
            "source": source,
            "fixture": fixture,
            "time_basis": "boarding_stop_arrival",
            "timezone": TIMEZONE_NAME,
            "request": req.to_dict(),
            "effective_dates": {
                "history_from": req.history_from.isoformat(),
                "history_to": req.history_to.isoformat(),
            },
            "status": early_status,
            "winner_line_key": None,
            "close_margin": False,
            "tradeoff": None,
            "p90_advantage": None,
            "shared_dates": [],
            "excluded_dates": [],
            "excluded_loop_rides": total_excluded_loops,
            "reasons": early_reasons,
            "warnings": warnings,
            "alternatives": candidates,
            "all_weather_fallback": None,
            "weather_status": "unavailable" if weather_lookup is None else "partial",
            "weather_breakdown": None,
            "weather_attribution": WEATHER_ATTRIBUTION,
            "freshness": freshness,
            "thresholds": THRESHOLDS,
        }

    # Steps 3-7 on the baseline ("all" weather) cohort.
    all_result = _evaluate_cohort(
        variants,
        variant_meta,
        normalized_rides,
        complete_dates_by_variant,
        excluded_loops,
        req.preference,
        cohort_label="all",
    )

    # Step 8: Weather breakdown (independent dry and wet cohorts).
    weather_breakdown = _build_weather_breakdown(
        variants,
        variant_meta,
        normalized_rides,
        complete_dates_by_variant,
        excluded_loops,
        req.preference,
        weather_lookup,
    )

    if req.weather == "all":
        primary = all_result
        all_weather_fallback = None
    else:
        primary = weather_breakdown["groups"][req.weather]
        all_weather_fallback = (
            {
                "status": all_result["status"],
                "winner_line_key": all_result["winner_line_key"],
                "tradeoff": all_result["tradeoff"],
                "shared_dates": all_result["shared_dates"],
                "reasons": all_result["reasons"],
                "alternatives": all_result["alternatives"],
            }
            if primary["status"] not in ("ok", "tie")
            else None
        )

    return {
        "source": source,
        "fixture": fixture,
        "time_basis": "boarding_stop_arrival",
        "timezone": TIMEZONE_NAME,
        "request": req.to_dict(),
        "effective_dates": {
            "history_from": req.history_from.isoformat(),
            "history_to": req.history_to.isoformat(),
        },
        "status": primary["status"],
        "winner_line_key": primary["winner_line_key"],
        "close_margin": primary["close_margin"],
        "tradeoff": primary["tradeoff"],
        "p90_advantage": primary["p90_advantage"],
        "shared_dates": primary["shared_dates"],
        "excluded_dates": primary["excluded_dates"],
        "excluded_loop_rides": total_excluded_loops,
        "reasons": primary["reasons"],
        "warnings": warnings,
        "alternatives": primary["alternatives"],
        "all_weather_fallback": all_weather_fallback,
        "weather_status": weather_breakdown["weather_status"],
        "weather_breakdown": weather_breakdown,
        "weather_attribution": WEATHER_ATTRIBUTION,
        "freshness": freshness,
        "thresholds": THRESHOLDS,
    }


def discover_candidates_from_rows(
    request: ComparisonRequest | dict,
    rides: list[dict],
    coverage: list[dict] | None = None,
    *,
    source: str = "warehouse",
    latest_service_date: date | None = None,
    today_il: date | None = None,
) -> dict:
    """Discover distinct valid route variants serving `origin -> destination` (pure, offline)."""
    req = normalize_request(
        request,
        latest_service_date=latest_service_date,
        today_il=today_il,
        require_line_keys=False,
    )
    effective_today = today_il if today_il is not None else datetime.now(ISRAEL_TZ).date()

    resolved_rides, excluded_loops, variant_meta = _resolve_rides(
        rides,
        operator_key=req.operator_key,
        line_keys=None,
    )
    inferred_latest = latest_service_date
    if inferred_latest is None and resolved_rides:
        inferred_latest = max(_parse_row_date(r) for r in resolved_rides)

    freshness = _build_freshness(req, inferred_latest, effective_today)
    normalized = _normalize_and_filter_rides(resolved_rides, req, weather_lookup=None)

    by_variant: dict[tuple[int, int], list[dict]] = {}
    for ride in normalized:
        by_variant.setdefault(ride["variant"], []).append(ride)

    complete_dates = _build_complete_dates_by_variant(coverage or [])
    candidates: list[dict] = []
    for variant in sorted(by_variant.keys(), key=lambda v: (v[1], v[0])):
        v_rides = by_variant[variant]
        avail_dates = {r["full_date"] for r in v_rides}
        meta = variant_meta.get(variant, {})
        entry = {
            "line_key": variant[1],
            "operator_key": variant[0],
            "line_number": meta.get("line_number", ""),
            "operator_name": meta.get("operator_name", ""),
            "route_name": meta.get("route_name", ""),
            "route_direction": meta.get("route_direction"),
            "raw_planned": len(v_rides),
            "available_dates_count": len(avail_dates),
            "excluded_loop_rides": excluded_loops.get(variant, 0),
        }
        if len(by_variant) == 1:
            # Include descriptive counts so single-option UX can show evidence directly.
            comp_dates = complete_dates.get(variant, set())
            retained = [r for r in v_rides if r["full_date"] in comp_dates]
            alt, _ = _evaluate_alternative(
                variant,
                meta,
                v_rides,
                retained,
                avail_dates,
                comp_dates,
                sorted(avail_dates & comp_dates),
                excluded_loops.get(variant, 0),
            )
            entry["evidence"] = alt
        candidates.append(entry)

    total_excluded_loops = sum(excluded_loops.values())
    if not candidates:
        status = "choose_variant" if total_excluded_loops > 0 else "no_history"
        reasons = ["ambiguous_loop"] if total_excluded_loops > 0 else ["no_history"]
    elif len(candidates) == 1:
        status = "single_option"
        reasons = ["single_option"]
    else:
        status = "ok"
        reasons = []

    return {
        "source": source,
        "time_basis": "boarding_stop_arrival",
        "timezone": TIMEZONE_NAME,
        "request": req.to_dict(),
        "effective_dates": {
            "history_from": req.history_from.isoformat(),
            "history_to": req.history_to.isoformat(),
        },
        "status": status,
        "candidates": candidates,
        "excluded_loop_rides": total_excluded_loops,
        "reasons": reasons,
        "freshness": freshness,
    }


def evaluate_line_history(
    request: LineHistoryRequest | dict,
    row: dict | None,
    *,
    line_info: dict | None = None,
    source: str = "warehouse",
    latest_service_date: date | None = None,
    today_il: date | None = None,
) -> dict:
    """Apply Section 5 (`telegram-bot.md`) thresholds to an aggregated single-line history row."""
    req = normalize_line_history_request(
        request,
        latest_service_date=latest_service_date,
        today_il=today_il,
    )
    effective_today = today_il if today_il is not None else datetime.now(ISRAEL_TZ).date()
    data_row = row or {}

    planned = int(data_row.get("planned") or 0)
    matched = int(data_row.get("matched") or 0)
    unmatched = max(0, planned - matched)
    service_days = int(data_row.get("service_days") or 0)
    duration_samples = int(data_row.get("duration_samples") or 0)
    duration_days = int(data_row.get("duration_days") or 0)

    raw_last = data_row.get("last_service_date")
    last_service_date = (
        _parse_iso_date(raw_last, "last_service_date") if raw_last is not None else None
    )
    freshness = _build_freshness(req, latest_service_date or last_service_date, effective_today)

    info = line_info or {}
    base = {
        "source": source,
        "time_basis": "route_departure",
        "timezone": TIMEZONE_NAME,
        "request": req.to_dict(),
        "effective_dates": {
            "history_from": req.history_from.isoformat(),
            "history_to": req.history_to.isoformat(),
        },
        "line": {
            "line_key": req.line_key,
            "operator_key": req.operator_key,
            "line_number": str(info.get("line_number") or ""),
            "operator_name": info.get("operator_name") or "",
            "route_name": info.get("route_name") or "",
            "route_direction": info.get("route_direction"),
        },
        "planned": planned,
        "matched": matched,
        "unmatched": unmatched,
        "service_days": service_days,
        "duration_samples": duration_samples,
        "duration_days": duration_days,
        "last_service_date": last_service_date.isoformat() if last_service_date else None,
        "freshness": freshness,
        "thresholds": {
            "min_planned": MIN_PLANNED,
            "min_service_days": MIN_SHARED_DATES,
            "min_duration_samples": MIN_DURATION_SAMPLES,
            "min_duration_days": MIN_DURATION_DAYS,
        },
    }

    if planned == 0:
        return {
            **base,
            "status": "no_history",
            "rating_eligible": False,
            "duration_eligible": False,
            "match_rate": None,
            "match_rate_pct": None,
            "unmatched_pct": None,
            "p50_min": None,
            "p90_min": None,
            "reasons": ["no_history"],
        }

    unmatched_pct = round(100.0 * unmatched / planned, 2)
    reasons: set[str] = set()

    rating_eligible = planned >= MIN_PLANNED and service_days >= MIN_SHARED_DATES
    if planned < MIN_PLANNED:
        reasons.add("too_few_planned")
    if service_days < MIN_SHARED_DATES:
        reasons.add("too_few_dates")

    if rating_eligible:
        match_rate = matched / planned
        match_rate_pct = round(100.0 * match_rate, 2)
    else:
        match_rate = None
        match_rate_pct = None

    raw_durations = data_row.get("duration_minutes")
    has_percentiles = (
        isinstance(raw_durations, (list, tuple))
        and len(raw_durations) == 2
        and _to_finite_float(raw_durations[0]) is not None
        and _to_finite_float(raw_durations[1]) is not None
    )
    duration_eligible = (
        duration_samples >= MIN_DURATION_SAMPLES
        and duration_days >= MIN_DURATION_DAYS
        and has_percentiles
    )
    if duration_samples < MIN_DURATION_SAMPLES:
        reasons.add("too_few_duration_samples")
    if duration_days < MIN_DURATION_DAYS:
        reasons.add("too_few_duration_days")

    if duration_eligible:
        p50_min = float(raw_durations[0])
        p90_min = float(raw_durations[1])
    else:
        p50_min = None
        p90_min = None

    status = "ok" if (rating_eligible or duration_eligible) else "insufficient_evidence"
    return {
        **base,
        "status": status,
        "rating_eligible": rating_eligible,
        "duration_eligible": duration_eligible,
        "match_rate": match_rate,
        "match_rate_pct": match_rate_pct,
        "unmatched_pct": unmatched_pct,
        "p50_min": p50_min,
        "p90_min": p90_min,
        "reasons": _order_reasons(reasons),
    }


# -- Thin Warehouse Entry Points --


def _date_to_key(day: date) -> int:
    return int(day.strftime("%Y%m%d"))


def compare(request: ComparisonRequest | dict) -> dict:
    """Read rides, stop coverage, and archive weather in one DB snapshot and compare lines."""
    from dashboard import data

    with data.read_snapshot() as conn:
        latest_date = data.fetch_latest_completed_service_date(conn=conn)
        req = normalize_request(
            request,
            latest_service_date=latest_date,
            require_line_keys=True,
        )
        date_from_key = _date_to_key(req.history_from)
        date_to_key = _date_to_key(req.history_to)
        line_key_list = list(req.line_keys) if req.line_keys is not None else []

        rides = data.fetch_pair_rides(
            req.origin,
            req.destination,
            date_from_key,
            date_to_key,
            line_keys=line_key_list,
            operator_key=req.operator_key,
            conn=conn,
        )
        if rides and {r["line_key"] for r in rides} != set(line_key_list):
            raise ValidationError(
                "Both lines must serve the selected stops in order.",
                field="line_keys",
                code="invalid_line_keys",
            )
        coverage = data.fetch_line_coverage(
            date_from_key,
            date_to_key,
            line_key_list,
            conn=conn,
        )
        weather = data.fetch_optional_weather(req.origin, req.history_from, req.history_to, conn)

    return compare_rows(
        req,
        rides,
        coverage,
        weather=weather,
        source="warehouse",
        latest_service_date=latest_date,
    )


def discover_candidates(request: ComparisonRequest | dict) -> dict:
    """Discover candidate line variants for an ordered stop pair in one DB snapshot."""
    from dashboard import data

    with data.read_snapshot() as conn:
        latest_date = data.fetch_latest_completed_service_date(conn=conn)
        req = normalize_request(
            request,
            latest_service_date=latest_date,
            require_line_keys=False,
        )
        date_from_key = _date_to_key(req.history_from)
        date_to_key = _date_to_key(req.history_to)
        rides = data.fetch_pair_rides(
            req.origin,
            req.destination,
            date_from_key,
            date_to_key,
            operator_key=req.operator_key,
            conn=conn,
        )
        discovered_keys = sorted({int(r["line_key"]) for r in rides})
        coverage = (
            data.fetch_line_coverage(date_from_key, date_to_key, discovered_keys, conn=conn)
            if discovered_keys
            else None
        )

    return discover_candidates_from_rows(
        req,
        rides,
        coverage=coverage,
        source="warehouse",
        latest_service_date=latest_date,
    )


def line_history(request: LineHistoryRequest | dict) -> dict:
    """Read aggregated full-route history for one line variant in one DB snapshot."""
    from dashboard import data

    with data.read_snapshot() as conn:
        latest_date = data.fetch_latest_completed_service_date(conn=conn)
        req = normalize_line_history_request(request, latest_service_date=latest_date)
        weekday_num = WEEKDAY_TO_DOW.get(req.weekday)
        row = data.fetch_line_history(
            req.line_key,
            req.operator_key,
            req.history_from,
            req.history_to,
            weekday_num,
            req.departure_hour,
            conn=conn,
        )
        info = data.fetch_line_info(req.line_key, req.operator_key, conn=conn)

    return evaluate_line_history(
        req,
        row,
        line_info=info,
        source="warehouse",
        latest_service_date=latest_date,
    )
