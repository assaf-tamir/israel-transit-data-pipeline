"""Pydantic v2 request and response schemas for the transit comparison HTTP API.

Explicit response models document the OpenAPI contract and ensure only intended
public fields are serialized (never raw GPS pings, SQL details, or credentials).
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# -- Health & Error Responses --


class HealthResponse(BaseModel):
    """Liveness response for GET /healthz."""

    status: Literal["ok"] = "ok"


class ErrorResponse(BaseModel):
    """Structured error payload for 422 validation errors and 503 outages."""

    code: str
    field: str | None = None
    detail: str


# -- Stop & Line Search --


class StopItem(BaseModel):
    """Public stop record returned by stop search."""

    stop_key: int
    name: str
    city: str


class StopSearchResponse(BaseModel):
    """Paginated stop search result."""

    items: list[StopItem]
    next_offset: int | None = None


class LineSearchItem(BaseModel):
    """Route variant returned by printed line number lookup."""

    line_key: int
    operator_key: int
    operator_name: str
    line_number: str
    route_name: str
    route_direction: str | None = None


class LineSearchResponse(BaseModel):
    """List of route variants matching a printed line number."""

    items: list[LineSearchItem]


# -- Request Bodies --


class CandidateRequest(BaseModel):
    """Request body for POST /v1/candidates."""

    model_config = ConfigDict(strict=True, extra="forbid")

    origin: int
    destination: int
    operator_key: int | None = None
    history_from: str | None = None
    history_to: str | None = None
    weekday: str = "all"
    board_hour: int = 8
    day_offset: int = 0


class ComparisonRequestBody(CandidateRequest):
    """Request body for POST /v1/comparisons."""

    line_keys: list[int]
    preference: str = "reliable"
    weather: str = "all"


# -- Shared Sub-Models --


class EffectiveDates(BaseModel):
    """Inclusive ISO date range evaluated for a request."""

    history_from: str
    history_to: str


class FreshnessInfo(BaseModel):
    """Source recency metadata and staleness indicator."""

    latest_service_date: str | None = None
    as_of_date: str
    age_days: int | None = None
    is_stale: bool


class NormalizedComparisonRequest(BaseModel):
    """Normalized comparison or candidate discovery parameters echoed back to clients."""

    origin: int
    destination: int
    line_keys: list[int] | None = None
    operator_key: int | None = None
    history_from: str
    history_to: str
    weekday: str
    board_hour: int
    day_offset: int
    preference: str
    weather: str


class NormalizedLineHistoryRequest(BaseModel):
    """Normalized full-route single-line history parameters echoed back to clients."""

    line_key: int
    operator_key: int
    history_from: str
    history_to: str
    weekday: str
    departure_hour: int


class FasterTypicalTradeoff(BaseModel):
    """Trade-off reported when the runner-up is typically faster than the reliability winner."""

    code: Literal["faster_typical"]
    line_key: int
    minutes: int
    minutes_exact: float


class MoreConsistentTradeoff(BaseModel):
    """Trade-off reported when the runner-up is more consistent than the fastest-typical winner."""

    code: Literal["more_consistent"]
    line_key: int
    points: int
    points_exact: float


TradeoffInfo = FasterTypicalTradeoff | MoreConsistentTradeoff


class P90Advantage(BaseModel):
    """Lower P90 tail-duration advantage between the two compared lines."""

    line_key: int
    minutes: int
    minutes_exact: float


class ExcludedDate(BaseModel):
    """Date excluded from the shared comparison intersection and why."""

    date: str
    reasons: list[str]
    missing_line_keys: list[int]
    incomplete_line_keys: list[int]


class VariantSummary(BaseModel):
    """Minimal variant identity used when disambiguation is required before ranking."""

    model_config = ConfigDict(extra="ignore")

    line_key: int
    operator_key: int
    line_number: str
    operator_name: str
    route_name: str
    route_direction: str | None = None
    raw_planned: int
    excluded_loop_rides: int


class AlternativeMetrics(BaseModel):
    """Public metrics, counts, and suppression reasons for one compared route variant."""

    model_config = ConfigDict(extra="ignore")

    line_key: int
    operator_key: int
    line_number: str
    operator_name: str
    route_name: str
    route_direction: str | None = None
    raw_planned: int
    planned: int
    matched: int
    valid_destination: int
    on_time: int
    valid_origin: int
    valid_pairs: int
    available_dates_count: int
    complete_dates_count: int
    shared_dates_count: int
    destination_dates_count: int
    pair_dates_count: int
    excluded_loop_rides: int
    match_rate: float | None = None
    match_rate_pct: float | None = None
    destination_coverage: float | None = None
    destination_coverage_pct: float | None = None
    punctuality: float | None = None
    punctuality_pct: float | None = None
    pair_coverage: float | None = None
    pair_coverage_pct: float | None = None
    score_raw: float | None = None
    score: int | None = None
    scheduled_p50_min: float | None = None
    p50_min: float | None = None
    p90_min: float | None = None
    origin_delay_p10_min: float | None = None
    destination_delay_p90_min: float | None = None
    suppression_reasons: list[str]
    score_reasons: list[str]
    pair_reasons: list[str]


class CohortResult(BaseModel):
    """Independent cohort evaluation result (used for dry and wet weather groups)."""

    status: str
    winner_line_key: int | None = None
    close_margin: bool
    tradeoff: TradeoffInfo | None = None
    p90_advantage: P90Advantage | None = None
    shared_dates: list[str]
    excluded_dates: list[ExcludedDate]
    reasons: list[str]
    alternatives: list[AlternativeMetrics]


class WeatherGroups(BaseModel):
    """Separate dry and wet cohort evaluations."""

    dry: CohortResult
    wet: CohortResult


class WeatherLineSummary(BaseModel):
    """Per-line dry vs. wet P90 duration summary."""

    line_key: int
    line_number: str
    dry_p90_min: float | None = None
    wet_p90_min: float | None = None
    p90_diff_min: float | None = None
    dry_pairs: int
    wet_pairs: int
    dry_dates: int
    wet_dates: int


class WeatherAttribution(BaseModel):
    """Provider attribution required for Open-Meteo data."""

    provider: str
    url: str
    license: str
    license_url: str
    note: str


class WeatherBreakdown(BaseModel):
    """Weather coverage, source metadata, and dry/wet cohort comparison."""

    weather_status: Literal["complete", "partial", "unavailable"]
    source_kind: str | None = None
    last_fetched_at: str | None = None
    matched_rides: int
    total_rides: int
    weather_match_rate: float | None = None
    weather_match_rate_pct: float | None = None
    groups: WeatherGroups
    by_line: list[WeatherLineSummary]
    attribution: WeatherAttribution


class AllWeatherFallback(BaseModel):
    """Baseline all-weather result surfaced when a wet/dry filter lacks evidence."""

    status: str
    winner_line_key: int | None = None
    tradeoff: TradeoffInfo | None = None
    shared_dates: list[str]
    reasons: list[str]
    alternatives: list[AlternativeMetrics]


class ComparisonThresholds(BaseModel):
    """Minimum evidence thresholds applied to route comparisons."""

    min_shared_dates: int
    min_planned: int
    min_valid_destination: int
    min_destination_coverage: float
    min_valid_pairs: int
    min_pair_coverage: float
    min_delay_samples: int
    min_delay_coverage: float
    on_time_min_delay_min: float
    on_time_max_delay_min: float
    wet_threshold_mm: float
    max_history_days: int


# -- Top-Level Route Responses --


class ComparisonResponse(BaseModel):
    """Public response for POST /v1/comparisons and GET /v1/examples/{name}."""

    model_config = ConfigDict(extra="ignore")

    source: Literal["warehouse", "demo"]
    fixture: str | None = None
    time_basis: Literal["boarding_stop_arrival"]
    timezone: str
    request: NormalizedComparisonRequest
    effective_dates: EffectiveDates
    status: Literal[
        "ok",
        "tie",
        "insufficient_evidence",
        "no_history",
        "single_option",
        "choose_variant",
    ]
    winner_line_key: int | None = None
    close_margin: bool
    tradeoff: TradeoffInfo | None = None
    p90_advantage: P90Advantage | None = None
    shared_dates: list[str]
    excluded_dates: list[ExcludedDate]
    excluded_loop_rides: int
    reasons: list[str]
    warnings: list[str]
    alternatives: list[AlternativeMetrics | VariantSummary]
    all_weather_fallback: AllWeatherFallback | None = None
    weather_status: Literal["complete", "partial", "unavailable"]
    weather_breakdown: WeatherBreakdown | None = None
    weather_attribution: WeatherAttribution
    freshness: FreshnessInfo
    thresholds: ComparisonThresholds


class CandidateOption(BaseModel):
    """Discovered direct route variant serving origin -> destination."""

    model_config = ConfigDict(extra="ignore")

    line_key: int
    operator_key: int
    line_number: str
    operator_name: str
    route_name: str
    route_direction: str | None = None
    raw_planned: int
    available_dates_count: int
    excluded_loop_rides: int
    evidence: AlternativeMetrics | None = Field(default=None)


class CandidatesResponse(BaseModel):
    """Public response for POST /v1/candidates."""

    model_config = ConfigDict(extra="ignore")

    source: Literal["warehouse", "demo"]
    time_basis: Literal["boarding_stop_arrival"]
    timezone: str
    request: NormalizedComparisonRequest
    effective_dates: EffectiveDates
    status: Literal["ok", "single_option", "no_history", "choose_variant"]
    candidates: list[CandidateOption]
    excluded_loop_rides: int
    reasons: list[str]
    freshness: FreshnessInfo


class LineInfo(BaseModel):
    """Route variant identity returned inside single-line history responses."""

    line_key: int
    operator_key: int
    line_number: str
    operator_name: str
    route_name: str
    route_direction: str | None = None


class LineHistoryThresholds(BaseModel):
    """Minimum evidence thresholds applied to full-route single-line history."""

    min_planned: int
    min_service_days: int
    min_duration_samples: int
    min_duration_days: int


class LineHistoryResponse(BaseModel):
    """Public response for GET /v1/lines/{line_key}/history."""

    model_config = ConfigDict(extra="ignore")

    source: Literal["warehouse", "demo"]
    time_basis: Literal["route_departure"]
    timezone: str
    request: NormalizedLineHistoryRequest
    effective_dates: EffectiveDates
    line: LineInfo
    status: Literal["ok", "insufficient_evidence", "no_history"]
    planned: int
    matched: int
    unmatched: int
    service_days: int
    duration_samples: int
    duration_days: int
    rating_eligible: bool
    duration_eligible: bool
    match_rate: float | None = None
    match_rate_pct: float | None = None
    unmatched_pct: float | None = None
    p50_min: float | None = None
    p90_min: float | None = None
    last_service_date: str | None = None
    reasons: list[str]
    freshness: FreshnessInfo
    thresholds: LineHistoryThresholds
