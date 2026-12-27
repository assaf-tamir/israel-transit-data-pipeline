/**
 * TypeScript mirrors of the FastAPI public contract and `dashboard/comparison.py`
 * response schema. All transit calculations, ranking, rounding, and thresholds live
 * exclusively in Python.
 */

export type Weekday = "sun" | "mon" | "tue" | "wed" | "thu" | "fri" | "sat" | "all";
export type Preference = "reliable" | "fastest";
export type WeatherFilter = "all" | "wet" | "dry";
export type DataSource = "warehouse" | "demo";
export type DemoFixtureName = "complete" | "sparse";

export type ComparisonStatus =
  | "ok"
  | "tie"
  | "insufficient_evidence"
  | "no_history"
  | "single_option"
  | "choose_variant";

export type CandidatesStatus = "ok" | "single_option" | "no_history" | "choose_variant";
export type WeatherStatus = "complete" | "partial" | "unavailable";

export interface HealthResponse {
  status: string;
}

export interface StopItem {
  stop_key: number;
  name: string;
  city: string;
}

export interface StopSearchResponse {
  items: StopItem[];
  next_offset: number | null;
}

export interface CandidateRequestPayload {
  origin: number;
  destination: number;
  operator_key?: number | null;
  history_from?: string | null;
  history_to?: string | null;
  weekday: Weekday;
  board_hour: number;
  day_offset: 0 | 1;
}

export interface ComparisonRequestPayload extends CandidateRequestPayload {
  line_keys: number[];
  preference: Preference;
  weather: WeatherFilter;
}

export interface NormalizedComparisonRequest {
  origin: number;
  destination: number;
  line_keys: number[] | null;
  operator_key: number | null;
  history_from: string;
  history_to: string;
  weekday: Weekday;
  board_hour: number;
  day_offset: 0 | 1;
  preference: Preference;
  weather: WeatherFilter;
}

export interface EffectiveDates {
  history_from: string;
  history_to: string;
}

export interface FreshnessInfo {
  latest_service_date: string | null;
  as_of_date: string;
  age_days: number | null;
  is_stale: boolean;
}

export interface WeatherAttribution {
  provider: string;
  url: string;
  license: string;
  license_url: string;
  note: string;
}

export interface ExcludedDateItem {
  date: string;
  reasons: string[];
  missing_line_keys: number[];
  incomplete_line_keys: number[];
}

export interface TradeoffFasterTypical {
  code: "faster_typical";
  line_key: number;
  minutes: number;
  minutes_exact: number;
}

export interface TradeoffMoreConsistent {
  code: "more_consistent";
  line_key: number;
  points: number;
  points_exact: number;
}

export type TradeoffInfo = TradeoffFasterTypical | TradeoffMoreConsistent;

export interface P90AdvantageInfo {
  line_key: number;
  minutes: number;
  minutes_exact: number;
}

export interface AlternativeResult {
  line_key: number;
  operator_key: number;
  line_number: string;
  operator_name: string;
  route_name: string;
  route_direction: string | null;
  raw_planned: number;
  planned?: number;
  matched?: number;
  valid_destination?: number;
  on_time?: number;
  valid_origin?: number;
  valid_pairs?: number;
  available_dates_count?: number;
  complete_dates_count?: number;
  shared_dates_count?: number;
  destination_dates_count?: number;
  pair_dates_count?: number;
  excluded_loop_rides?: number;
  match_rate?: number | null;
  match_rate_pct?: number | null;
  destination_coverage?: number | null;
  destination_coverage_pct?: number | null;
  punctuality?: number | null;
  punctuality_pct?: number | null;
  pair_coverage?: number | null;
  pair_coverage_pct?: number | null;
  score_raw?: number | null;
  score: number | null;
  scheduled_p50_min?: number | null;
  p50_min: number | null;
  p90_min: number | null;
  origin_delay_p10_min?: number | null;
  destination_delay_p90_min?: number | null;
  suppression_reasons?: string[];
  score_reasons?: string[];
  pair_reasons?: string[];
}

export interface CandidateLine {
  line_key: number;
  operator_key: number;
  line_number: string;
  operator_name: string;
  route_name: string;
  route_direction: string | null;
  raw_planned: number;
  available_dates_count: number;
  excluded_loop_rides: number;
  evidence?: AlternativeResult | null;
}

export interface CandidatesResponse {
  source: DataSource;
  time_basis: string;
  timezone: string;
  request: NormalizedComparisonRequest;
  effective_dates: EffectiveDates;
  status: CandidatesStatus;
  candidates: CandidateLine[];
  excluded_loop_rides: number;
  reasons: string[];
  freshness: FreshnessInfo;
}

export interface WeatherCohortSummary {
  status: ComparisonStatus;
  winner_line_key: number | null;
  close_margin: boolean;
  tradeoff: TradeoffInfo | null;
  p90_advantage: P90AdvantageInfo | null;
  shared_dates: string[];
  excluded_dates: ExcludedDateItem[];
  reasons: string[];
  alternatives: AlternativeResult[];
}

export interface WeatherByLine {
  line_key: number;
  line_number: string;
  dry_p90_min: number | null;
  wet_p90_min: number | null;
  p90_diff_min: number | null;
  dry_pairs: number;
  wet_pairs: number;
  dry_dates: number;
  wet_dates: number;
}

export interface WeatherBreakdown {
  weather_status: WeatherStatus;
  source_kind: string | null;
  last_fetched_at: string | null;
  matched_rides: number;
  total_rides: number;
  weather_match_rate: number | null;
  weather_match_rate_pct: number | null;
  groups: {
    dry: WeatherCohortSummary;
    wet: WeatherCohortSummary;
  };
  by_line: WeatherByLine[];
  attribution: WeatherAttribution;
}

export interface AllWeatherFallback {
  status: ComparisonStatus;
  winner_line_key: number | null;
  tradeoff: TradeoffInfo | null;
  shared_dates: string[];
  reasons: string[];
  alternatives: AlternativeResult[];
}

export interface ComparisonThresholds {
  min_shared_dates: number;
  min_planned: number;
  min_valid_destination: number;
  min_destination_coverage: number;
  min_valid_pairs: number;
  min_pair_coverage: number;
  min_delay_samples: number;
  min_delay_coverage: number;
  on_time_min_delay_min: number;
  on_time_max_delay_min: number;
  wet_threshold_mm: number;
  max_history_days: number;
}

export interface ComparisonResponse {
  source: DataSource;
  fixture: string | null;
  time_basis: string;
  timezone: string;
  request: NormalizedComparisonRequest;
  effective_dates: EffectiveDates;
  status: ComparisonStatus;
  winner_line_key: number | null;
  close_margin: boolean;
  tradeoff: TradeoffInfo | null;
  p90_advantage: P90AdvantageInfo | null;
  shared_dates: string[];
  excluded_dates: ExcludedDateItem[];
  excluded_loop_rides: number;
  reasons: string[];
  warnings: string[];
  alternatives: AlternativeResult[];
  all_weather_fallback: AllWeatherFallback | null;
  weather_status: WeatherStatus;
  weather_breakdown: WeatherBreakdown | null;
  weather_attribution: WeatherAttribution;
  freshness: FreshnessInfo;
  thresholds: ComparisonThresholds;
}

export interface ApiErrorPayload {
  code?: string;
  field?: string | null;
  detail?: unknown;
}
