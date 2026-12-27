import React, { createContext, useContext, useEffect, useRef, useState } from "react";
import {
  ApiClientError,
  compareRoutes,
  discoverCandidates,
  getExample,
  type ApiRequestOptions,
} from "../lib/api";
import type { Locale } from "../i18n/strings";
import type {
  AlternativeResult,
  CandidateLine,
  CandidateRequestPayload,
  CandidatesResponse,
  ComparisonRequestPayload,
  ComparisonResponse,
  DemoFixtureName,
  Preference,
  StopItem,
  WeatherFilter,
  Weekday,
} from "../types/comparison";

export interface ComparisonApiClient {
  discoverCandidates: (
    payload: CandidateRequestPayload,
    options?: ApiRequestOptions
  ) => Promise<CandidatesResponse>;
  compareRoutes: (
    payload: ComparisonRequestPayload,
    options?: ApiRequestOptions
  ) => Promise<ComparisonResponse>;
  getExample: (
    name: DemoFixtureName,
    params?: { preference?: Preference; weather?: WeatherFilter },
    options?: ApiRequestOptions
  ) => Promise<ComparisonResponse>;
}

const DEFAULT_API_CLIENT: ComparisonApiClient = {
  discoverCandidates,
  compareRoutes,
  getExample,
};

export interface PreviousResultSnapshot {
  result: ComparisonResponse;
  fetchedAtIso: string;
  originLabel: string;
  destinationLabel: string;
  weekday: Weekday;
  boardHour: number;
  dayOffset: 0 | 1;
  preference: Preference;
  weather: WeatherFilter;
}

export interface ComparisonFormState {
  origin: StopItem | null;
  destination: StopItem | null;
  weekday: Weekday;
  boardHour: number;
  dayOffset: 0 | 1;
  preference: Preference;
  weather: WeatherFilter;
  operatorKey: number | null;
  historyFrom: string | null;
  historyTo: string | null;
}

export interface ComparisonState {
  locale: Locale;
  form: ComparisonFormState;
  candidatesResponse: CandidatesResponse | null;
  selectedLineKeys: number[];
  singleOptionCandidate: CandidateLine | null;
  result: ComparisonResponse | null;
  resultFetchedAtIso: string | null;
  previousResult: PreviousResultSnapshot | null;
  isLoadingCandidates: boolean;
  isLoadingComparison: boolean;
  candidatesError: ApiClientError | null;
  comparisonError: ApiClientError | null;
  demoNotice: string | null;
  fieldErrors: Record<string, string>;
}

export interface AlternativeRowViewModel {
  alternative: AlternativeResult;
  isHighlightedWinner: boolean;
  isTie: boolean;
}

export interface ResultsViewModel {
  rows: AlternativeRowViewModel[];
  isDemo: boolean;
  isTie: boolean;
  hasWinner: boolean;
  showWetGapBanner: boolean;
  isStale: boolean;
  lineLabelByKey: Record<number, string>;
}

/**
 * Pure presentation mapper for Results screen.
 * CRITICAL: Preserves `result.alternatives` in EXACT server order (never sorts or computes scores).
 * On `tie`, `isHighlightedWinner` is strictly false for every row so first position never implies a winner.
 */
export function deriveResultsViewModel(result: ComparisonResponse): ResultsViewModel {
  const isTie = result.status === "tie";
  const hasWinner = result.status === "ok" && result.winner_line_key !== null;

  const lineLabelByKey: Record<number, string> = {};
  const rows: AlternativeRowViewModel[] = result.alternatives.map((alt) => {
    lineLabelByKey[alt.line_key] = alt.line_number || String(alt.line_key);
    return {
      alternative: alt,
      isHighlightedWinner: hasWinner && alt.line_key === result.winner_line_key,
      isTie,
    };
  });

  const requestedWeather = result.request.weather;
  const showWetGapBanner =
    (requestedWeather === "wet" || requestedWeather === "dry") &&
    (result.status === "insufficient_evidence" ||
      result.status === "no_history" ||
      result.all_weather_fallback !== null ||
      result.reasons.includes("too_few_wet_dates") ||
      result.reasons.includes("too_few_dry_dates") ||
      result.reasons.includes("weather_unavailable"));

  const isStale = Boolean(result.freshness?.is_stale) || result.warnings.includes("stale_history");

  return {
    rows,
    isDemo: result.source === "demo",
    isTie,
    hasWinner,
    showWetGapBanner,
    isStale,
    lineLabelByKey,
  };
}

export function createInitialComparisonState(locale: Locale = "he"): ComparisonState {
  return {
    locale,
    form: {
      origin: null,
      destination: null,
      weekday: "all",
      boardHour: 8,
      dayOffset: 0,
      preference: "reliable",
      weather: "all",
      operatorKey: null,
      historyFrom: null,
      historyTo: null,
    },
    candidatesResponse: null,
    selectedLineKeys: [],
    singleOptionCandidate: null,
    result: null,
    resultFetchedAtIso: null,
    previousResult: null,
    isLoadingCandidates: false,
    isLoadingComparison: false,
    candidatesError: null,
    comparisonError: null,
    demoNotice: null,
    fieldErrors: {},
  };
}

type LastComparisonAction =
  | { kind: "warehouse"; payload: ComparisonRequestPayload }
  | { kind: "demo"; fixture: DemoFixtureName; preference: Preference; weather: WeatherFilter };

type Listener = () => void;

/**
 * Stateful comparison controller used by `ComparisonProvider` and tested directly in Jest.
 * Enforces monotonic `requestId` + `AbortController` cancellation so late earlier responses
 * are always discarded when stops, preferences, or weather filters change.
 */
export class ComparisonStore {
  private state: ComparisonState;
  private readonly listeners = new Set<Listener>();
  private readonly api: ComparisonApiClient;
  private readonly now: () => string;

  private candidatesRequestSeq = 0;
  private candidatesAbortController: AbortController | null = null;

  private comparisonRequestSeq = 0;
  private comparisonAbortController: AbortController | null = null;

  private lastComparisonAction: LastComparisonAction | null = null;

  constructor(options?: {
    api?: ComparisonApiClient;
    initialLocale?: Locale;
    now?: () => string;
  }) {
    this.api = options?.api ?? DEFAULT_API_CLIENT;
    this.now = options?.now ?? (() => new Date().toISOString());
    this.state = createInitialComparisonState(options?.initialLocale ?? "he");
  }

  getState(): ComparisonState {
    return this.state;
  }

  subscribe(listener: Listener): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  private setState(updater: (prev: ComparisonState) => ComparisonState): void {
    this.state = updater(this.state);
    for (const listener of this.listeners) {
      listener();
    }
  }

  private abortCandidates(): void {
    this.candidatesRequestSeq += 1;
    if (this.candidatesAbortController) {
      this.candidatesAbortController.abort();
      this.candidatesAbortController = null;
    }
  }

  private abortComparison(): void {
    this.comparisonRequestSeq += 1;
    if (this.comparisonAbortController) {
      this.comparisonAbortController.abort();
      this.comparisonAbortController = null;
    }
  }

  private buildSnapshot(
    result: ComparisonResponse,
    fetchedAtIso: string
  ): PreviousResultSnapshot {
    const { form } = this.state;
    const originLabel =
      form.origin && form.origin.stop_key === result.request.origin
        ? `${form.origin.name} (${form.origin.stop_key})`
        : String(result.request.origin);
    const destinationLabel =
      form.destination && form.destination.stop_key === result.request.destination
        ? `${form.destination.name} (${form.destination.stop_key})`
        : String(result.request.destination);

    return {
      result,
      fetchedAtIso,
      originLabel,
      destinationLabel,
      weekday: result.request.weekday,
      boardHour: result.request.board_hour,
      dayOffset: result.request.day_offset,
      preference: result.request.preference,
      weather: result.request.weather,
    };
  }

  setLocale(locale: Locale): void {
    this.setState((prev) => ({ ...prev, locale }));
  }

  toggleLocale(): void {
    this.setLocale(this.state.locale === "he" ? "en" : "he");
  }

  // A new boarding window or stop pair invalidates discovery and its evidence.
  private changeJourney(changes: Partial<ComparisonFormState>): void {
    this.abortCandidates();
    this.abortComparison();
    this.lastComparisonAction = null;
    this.setState((prev) => ({
      ...createInitialComparisonState(prev.locale),
      form: { ...prev.form, historyFrom: null, historyTo: null, ...changes },
    }));
  }

  setOrigin(origin: StopItem | null): void {
    this.changeJourney({ origin, destination: null });
  }

  setDestination(destination: StopItem | null): void {
    this.changeJourney({ destination });
  }

  async swapStops(): Promise<CandidatesResponse | null> {
    const { origin, destination } = this.state.form;
    this.changeJourney({ origin: destination, destination: origin });
    return this.loadCandidates();
  }

  setWeekday(weekday: Weekday): void {
    if (weekday !== this.state.form.weekday) this.changeJourney({ weekday });
  }

  setBoardHour(hour: number): void {
    const boardHour = Math.max(0, Math.min(23, Math.trunc(hour)));
    if (boardHour !== this.state.form.boardHour) this.changeJourney({ boardHour });
  }

  setDayOffset(dayOffset: 0 | 1): void {
    if (dayOffset !== this.state.form.dayOffset) this.changeJourney({ dayOffset });
  }

  private changeFilters(filters: Partial<Pick<ComparisonFormState, "weather" | "preference">>) {
    this.abortComparison();
    this.lastComparisonAction = null;
    this.setState((prev) => ({
      ...prev,
      form: { ...prev.form, ...filters },
      isLoadingComparison: false,
      comparisonError: null,
      result: null,
      previousResult: null,
    }));
  }

  setPreference(preference: Preference): void {
    this.changeFilters({ preference });
  }

  setWeather(weather: WeatherFilter): void {
    this.changeFilters({ weather });
  }

  toggleSelectedLineKey(lineKey: number): void {
    this.changeFilters({});
    this.setState((prev) => {
      const exists = prev.selectedLineKeys.includes(lineKey);
      let next: number[];
      if (exists) {
        next = prev.selectedLineKeys.filter((k) => k !== lineKey);
      } else if (prev.selectedLineKeys.length >= 2) {
        next = [prev.selectedLineKeys[1], lineKey];
      } else {
        next = [...prev.selectedLineKeys, lineKey];
      }
      return {
        ...prev,
        selectedLineKeys: next,
        fieldErrors: { ...prev.fieldErrors, line_keys: "" },
      };
    });
  }

  openSingleOptionEvidence(candidate: CandidateLine): void {
    this.setState((prev) => ({
      ...prev,
      singleOptionCandidate: candidate,
      result: null,
    }));
  }

  async loadCandidates(): Promise<CandidatesResponse | null> {
    const { form } = this.state;
    if (!form.origin || !form.destination) {
      return null;
    }

    this.changeJourney({});
    const requestId = this.candidatesRequestSeq;
    const controller = new AbortController();
    this.candidatesAbortController = controller;

    this.setState((prev) => ({
      ...prev,
      isLoadingCandidates: true,
      candidatesError: null,
      demoNotice: null,
      fieldErrors: {},
    }));

    const payload: CandidateRequestPayload = {
      origin: form.origin.stop_key,
      destination: form.destination.stop_key,
      operator_key: form.operatorKey,
      history_from: form.historyFrom,
      history_to: form.historyTo,
      weekday: form.weekday,
      board_hour: form.boardHour,
      day_offset: form.dayOffset,
    };

    try {
      const response = await this.api.discoverCandidates(payload, {
        signal: controller.signal,
      });

      if (requestId !== this.candidatesRequestSeq) {
        return null;
      }

      const defaultSelected =
        response.candidates.length === 2
          ? response.candidates.map((c) => c.line_key)
          : [];
      const singleCandidate =
        response.status === "single_option" && response.candidates.length === 1
          ? response.candidates[0]
          : null;

      this.setState((prev) => ({
        ...prev,
        form: {
          ...prev.form,
          historyFrom: response.effective_dates.history_from,
          historyTo: response.effective_dates.history_to,
        },
        candidatesResponse: response,
        selectedLineKeys: defaultSelected,
        singleOptionCandidate: singleCandidate,
        isLoadingCandidates: false,
        candidatesError: null,
      }));
      return response;
    } catch (err) {
      if (requestId !== this.candidatesRequestSeq) {
        return null;
      }
      if (err instanceof ApiClientError && err.kind === "aborted") {
        return null;
      }
      const apiErr =
        err instanceof ApiClientError
          ? err
          : new ApiClientError({
              kind: "network",
              status: null,
              code: "network_error",
              detail: err instanceof Error ? err.message : "Failed to discover candidates.",
            });

      this.setState((prev) => ({
        ...prev,
        isLoadingCandidates: false,
        candidatesError: apiErr,
        fieldErrors:
          apiErr.kind === "validation" && apiErr.field
            ? { ...prev.fieldErrors, [apiErr.field]: apiErr.code }
            : prev.fieldErrors,
      }));
      return null;
    }
  }

  private async executeComparisonRequest(
    action: LastComparisonAction
  ): Promise<ComparisonResponse | null> {
    this.abortComparison();
    const requestId = this.comparisonRequestSeq;
    const controller = new AbortController();
    this.comparisonAbortController = controller;
    this.lastComparisonAction = action;

    // Preserve any active result as a clearly tagged previous snapshot before starting.
    const snapshotBeforeRequest =
      this.state.result && this.state.resultFetchedAtIso
        ? this.buildSnapshot(this.state.result, this.state.resultFetchedAtIso)
        : this.state.previousResult;

    this.setState((prev) => ({
      ...prev,
      isLoadingComparison: true,
      comparisonError: null,
      demoNotice: null,
      fieldErrors: {},
      previousResult: snapshotBeforeRequest,
    }));

    try {
      const response =
        action.kind === "demo"
          ? await this.api.getExample(
              action.fixture,
              {
                preference: action.preference,
                weather: action.weather,
              },
              { signal: controller.signal }
            )
          : await this.api.compareRoutes(action.payload, {
              signal: controller.signal,
            });

      if (requestId !== this.comparisonRequestSeq) {
        return null;
      }

      const timestamp = this.now();
      this.setState((prev) => ({
        ...prev,
        form: action.kind === "demo" ? prev.form : {
          ...prev.form,
          weekday: response.request.weekday,
          boardHour: response.request.board_hour,
          dayOffset: response.request.day_offset,
          preference: response.request.preference,
          weather: response.request.weather,
          historyFrom: response.effective_dates.history_from,
          historyTo: response.effective_dates.history_to,
        },
        result: response,
        resultFetchedAtIso: timestamp,
        previousResult: null,
        isLoadingComparison: false,
        comparisonError: null,
        demoNotice: null,
      }));
      return response;
    } catch (err) {
      if (requestId !== this.comparisonRequestSeq) {
        return null;
      }
      if (err instanceof ApiClientError && err.kind === "aborted") {
        return null;
      }
      const apiErr =
        err instanceof ApiClientError
          ? err
          : new ApiClientError({
              kind: "network",
              status: null,
              code: "network_error",
              detail: err instanceof Error ? err.message : "Failed to load comparison.",
            });

      // On failure: NEVER attach old numbers to the new failed request.
      // Clear `result` and keep `previousResult` explicitly tagged with its own filters & timestamp.
      this.setState((prev) => ({
        ...prev,
        result: null,
        resultFetchedAtIso: null,
        previousResult: snapshotBeforeRequest,
        isLoadingComparison: false,
        comparisonError: apiErr,
        demoNotice: apiErr.kind === "demo_disabled" ? "demo_disabled" : prev.demoNotice,
        fieldErrors:
          apiErr.kind === "validation" && apiErr.field
            ? { ...prev.fieldErrors, [apiErr.field]: apiErr.code }
            : prev.fieldErrors,
      }));
      return null;
    }
  }

  async submitComparison(): Promise<ComparisonResponse | null> {
    const { form, selectedLineKeys } = this.state;
    if (!form.origin || !form.destination) {
      this.setState((prev) => ({
        ...prev,
        fieldErrors: {
          ...prev.fieldErrors,
          origin: !form.origin ? "invalid_origin" : "",
          destination: !form.destination ? "invalid_destination" : "",
        },
      }));
      return null;
    }
    if (selectedLineKeys.length !== 2) {
      this.setState((prev) => ({
        ...prev,
        fieldErrors: {
          ...prev.fieldErrors,
          line_keys: "invalid_line_keys",
        },
      }));
      return null;
    }

    const payload: ComparisonRequestPayload = {
      origin: form.origin.stop_key,
      destination: form.destination.stop_key,
      line_keys: [selectedLineKeys[0], selectedLineKeys[1]],
      operator_key: form.operatorKey,
      history_from: form.historyFrom,
      history_to: form.historyTo,
      weekday: form.weekday,
      board_hour: form.boardHour,
      day_offset: form.dayOffset,
      preference: form.preference,
      weather: form.weather,
    };

    return this.executeComparisonRequest({ kind: "warehouse", payload });
  }

  async loadDemoExample(
    fixture: DemoFixtureName,
    overrides?: { preference?: Preference; weather?: WeatherFilter }
  ): Promise<ComparisonResponse | null> {
    const preference = overrides?.preference ?? this.state.form.preference;
    const weather = overrides?.weather ?? this.state.form.weather;
    return this.executeComparisonRequest({
      kind: "demo",
      fixture,
      preference,
      weather,
    });
  }

  // Results requests reuse the server's frozen dates, including after a failed retry.
  private async refreshResult(filters: Partial<Pick<ComparisonFormState, "weather" | "preference">>) {
    const active = this.state.result ?? this.state.previousResult?.result;
    if (!active) {
      this.changeFilters(filters);
      return null;
    }
    const { preference, weather } = { ...active.request, ...filters };
    if (active.source === "demo") {
      if (active.fixture !== "complete" && active.fixture !== "sparse") return null;
      return this.loadDemoExample(active.fixture, { preference, weather });
    }
    return this.executeComparisonRequest({
      kind: "warehouse",
      payload: {
        ...active.request,
        ...active.effective_dates,
        line_keys: active.request.line_keys ?? this.state.selectedLineKeys,
        preference,
        weather,
      },
    });
  }

  switchPreference(preference: Preference) {
    return this.refreshResult({ preference });
  }

  switchWeather(weather: WeatherFilter) {
    return this.refreshResult({ weather });
  }

  async retryLastComparison(): Promise<ComparisonResponse | null> {
    if (!this.lastComparisonAction) {
      return null;
    }
    return this.executeComparisonRequest(this.lastComparisonAction);
  }
}

interface ComparisonContextValue {
  state: ComparisonState;
  store: ComparisonStore;
}

const ComparisonContext = createContext<ComparisonContextValue | null>(null);

export function ComparisonProvider({
  children,
  initialLocale = "he",
}: {
  children: React.ReactNode;
  initialLocale?: Locale;
}) {
  const storeRef = useRef<ComparisonStore | null>(null);
  if (storeRef.current === null) {
    storeRef.current = new ComparisonStore({ initialLocale });
  }
  const store = storeRef.current;
  const [state, setState] = useState<ComparisonState>(() => store.getState());

  useEffect(() => {
    setState(store.getState());
    return store.subscribe(() => {
      setState(store.getState());
    });
  }, [store]);

  return (
    <ComparisonContext.Provider value={{ state, store }}>
      {children}
    </ComparisonContext.Provider>
  );
}

export function useComparison(): ComparisonContextValue {
  const ctx = useContext(ComparisonContext);
  if (!ctx) {
    throw new Error("useComparison must be used within a ComparisonProvider");
  }
  return ctx;
}
