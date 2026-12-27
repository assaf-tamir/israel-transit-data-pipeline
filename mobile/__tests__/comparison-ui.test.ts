import {
  ComparisonStore,
  deriveResultsViewModel,
  type ComparisonApiClient,
} from "../src/context/ComparisonContext";
import {
  formatHourWindow,
  formatMinutes,
  formatP90Advantage,
  formatRecommendationHeadline,
  explainDurations,
  formatDurationLimit,
  getStrings,
  formatScore,
  formatTradeoff,
  isRTL,
  translateReasonCode,
  type Locale,
} from "../src/i18n/strings";
import { ApiClientError } from "../src/lib/api";
import type {
  AlternativeResult,
  CandidatesResponse,
  ComparisonResponse,
  StopItem,
} from "../src/types/comparison";

function makeAlternative(overrides: Partial<AlternativeResult> & { line_key: number }): AlternativeResult {
  return {
    operator_key: 90,
    line_number: String(overrides.line_key),
    operator_name: "Demo Transit",
    route_name: "Central Library - University Gate",
    route_direction: "1",
    raw_planned: 100,
    planned: 100,
    matched: 95,
    valid_destination: 50,
    on_time: 45,
    valid_origin: 40,
    valid_pairs: 40,
    available_dates_count: 5,
    complete_dates_count: 5,
    shared_dates_count: 5,
    destination_dates_count: 5,
    pair_dates_count: 5,
    excluded_loop_rides: 0,
    match_rate: 0.95,
    match_rate_pct: 95,
    destination_coverage: 0.5263,
    destination_coverage_pct: 52.63,
    punctuality: 0.9,
    punctuality_pct: 90,
    pair_coverage: 0.4211,
    pair_coverage_pct: 42.11,
    score_raw: 85.5,
    score: 86,
    scheduled_p50_min: 14,
    p50_min: 14,
    p90_min: 18,
    origin_delay_p10_min: -1,
    destination_delay_p90_min: 4,
    suppression_reasons: [],
    score_reasons: [],
    pair_reasons: [],
    ...overrides,
  };
}

function makeComparisonResponse(overrides?: Partial<ComparisonResponse>): ComparisonResponse {
  const altA = makeAlternative({
    line_key: 9001,
    line_number: "A",
    score: 86,
    score_raw: 85.5,
    p50_min: 14,
    p90_min: 18,
  });
  const altB = makeAlternative({
    line_key: 9002,
    line_number: "B",
    matched: 100,
    on_time: 40,
    valid_pairs: 50,
    score: 80,
    score_raw: 80,
    p50_min: 11,
    p90_min: 21,
  });

  return {
    source: "warehouse",
    fixture: null,
    time_basis: "boarding_stop_arrival",
    timezone: "Asia/Jerusalem",
    request: {
      origin: 1001,
      destination: 2001,
      line_keys: [9001, 9002],
      operator_key: 90,
      history_from: "2026-11-03",
      history_to: "2026-12-01",
      weekday: "tue",
      board_hour: 8,
      day_offset: 0,
      preference: "reliable",
      weather: "all",
    },
    effective_dates: {
      history_from: "2026-11-03",
      history_to: "2026-12-01",
    },
    status: "ok",
    winner_line_key: 9001,
    close_margin: false,
    tradeoff: {
      code: "faster_typical",
      line_key: 9002,
      minutes: 3,
      minutes_exact: 3,
    },
    p90_advantage: {
      line_key: 9001,
      minutes: 3,
      minutes_exact: 3,
    },
    shared_dates: ["2026-11-03", "2026-11-10", "2026-11-17", "2026-11-24", "2026-12-01"],
    excluded_dates: [],
    excluded_loop_rides: 0,
    reasons: [],
    warnings: [],
    alternatives: [altA, altB],
    all_weather_fallback: null,
    weather_status: "unavailable",
    weather_breakdown: null,
    weather_attribution: {
      provider: "Open-Meteo",
      url: "https://open-meteo.com/",
      license: "CC BY 4.0",
      license_url: "https://creativecommons.org/licenses/by/4.0/",
      note: "Hourly precipitation is grouped into dry (< 0.1 mm) and wet (>= 0.1 mm) categories.",
    },
    freshness: {
      latest_service_date: "2026-12-01",
      as_of_date: "2026-12-02",
      age_days: 1,
      is_stale: false,
    },
    thresholds: {
      min_shared_dates: 4,
      min_planned: 20,
      min_valid_destination: 20,
      min_destination_coverage: 0.3,
      min_valid_pairs: 20,
      min_pair_coverage: 0.3,
      min_delay_samples: 20,
      min_delay_coverage: 0.3,
      on_time_min_delay_min: -2,
      on_time_max_delay_min: 5,
      wet_threshold_mm: 0.1,
      max_history_days: 84,
    },
    ...overrides,
  };
}

function makeCandidatesResponse(origin: number, destination: number): CandidatesResponse {
  return {
    source: "warehouse",
    time_basis: "boarding_stop_arrival",
    timezone: "Asia/Jerusalem",
    request: {
      origin,
      destination,
      line_keys: null,
      operator_key: null,
      history_from: "2026-11-03",
      history_to: "2026-12-01",
      weekday: "all",
      board_hour: 8,
      day_offset: 0,
      preference: "reliable",
      weather: "all",
    },
    effective_dates: {
      history_from: "2026-11-03",
      history_to: "2026-12-01",
    },
    status: "ok",
    candidates: [
      {
        line_key: 43959,
        operator_key: 16,
        line_number: "71",
        operator_name: "Superbus",
        route_name: "Tel Aviv - Rishon LeZion",
        route_direction: "2",
        raw_planned: 33,
        available_dates_count: 8,
        excluded_loop_rides: 0,
      },
      {
        line_key: 43399,
        operator_key: 16,
        line_number: "83",
        operator_name: "Superbus",
        route_name: "Tel Aviv - Rishon LeZion",
        route_direction: "2",
        raw_planned: 21,
        available_dates_count: 8,
        excluded_loop_rides: 0,
      },
    ],
    excluded_loop_rides: 0,
    reasons: [],
    freshness: {
      latest_service_date: "2026-12-20",
      as_of_date: "2026-12-21",
      age_days: 1,
      is_stale: false,
    },
  };
}

describe("Presentation & formatting invariants (server owns all transit math)", () => {
  test("preserves exact server order even when scores look intentionally unsorted", () => {
    const lowScoreFirst = makeAlternative({
      line_key: 9002,
      line_number: "B",
      score: 72,
      p50_min: 11,
      p90_min: 21,
    });
    const highScoreSecond = makeAlternative({
      line_key: 9001,
      line_number: "A",
      score: 94,
      p50_min: 14,
      p90_min: 18,
    });

    const response = makeComparisonResponse({
      winner_line_key: 9002,
      alternatives: [lowScoreFirst, highScoreSecond],
      request: {
        ...makeComparisonResponse().request,
        preference: "fastest",
      },
    });

    const vm = deriveResultsViewModel(response);
    expect(vm.rows.map((r) => r.alternative.line_number)).toEqual(["B", "A"]);
    expect(vm.rows.map((r) => r.alternative.score)).toEqual([72, 94]);
    expect(vm.rows[0].isHighlightedWinner).toBe(true);
    expect(vm.rows[1].isHighlightedWinner).toBe(false);
  });

  test("tie gives equal prominence — first row is NEVER highlighted as winner", () => {
    const response = makeComparisonResponse({
      status: "tie",
      winner_line_key: null,
      tradeoff: null,
      alternatives: [
        makeAlternative({ line_key: 9001, line_number: "A", score: 85, p50_min: 14, p90_min: 18 }),
        makeAlternative({ line_key: 9002, line_number: "B", score: 85, p50_min: 14, p90_min: 18 }),
      ],
    });

    const vm = deriveResultsViewModel(response);
    expect(vm.isTie).toBe(true);
    expect(vm.hasWinner).toBe(false);
    expect(vm.rows[0].isHighlightedWinner).toBe(false);
    expect(vm.rows[1].isHighlightedWinner).toBe(false);
    expect(vm.rows[0].isTie).toBe(true);
    expect(vm.rows[1].isTie).toBe(true);
  });

  test("formats null score as Too few observations while preserving measured 0", () => {
    expect(formatScore(null, "he")).toBe("אין מספיק תצפיות");
    expect(formatScore(null, "en")).toBe("Too few observations");
    expect(formatScore(0, "he")).toBe("0/100");
    expect(formatScore(0, "en")).toBe("0/100");
    expect(formatScore(86, "en")).toBe("86/100");

    expect(formatMinutes(null, "en")).toBe("—");
    expect(formatMinutes(0, "en")).toBe("0 min");
    expect(formatMinutes(0, "he")).toBe("0 דק'");
  });

  test("translates known reason codes and safely falls back for unfamiliar codes", () => {
    expect(translateReasonCode("too_few_dates", "en")).toContain("4 shared dates");
    expect(translateReasonCode("too_few_wet_dates", "he")).toContain("גשומים");
    expect(translateReasonCode("unexpected_future_code", "en")).toContain("unexpected future code");
    expect(translateReasonCode("unexpected_future_code", "he")).toContain("unexpected future code");
  });

  test("labels trip times as limits and explains both percentiles in the details", () => {
    const [a] = makeComparisonResponse().alternatives;
    expect(getStrings("he").typicalLabel).toBe("חצי מהנסיעות");
    expect(getStrings("he").p90Label).toBe("9 מתוך 10 נסיעות");
    expect(formatDurationLimit(a.p50_min, "he")).toBe("עד 14 דק'");
    expect(formatDurationLimit(a.p90_min, "en")).toBe("Up to 18 min");
    expect(formatDurationLimit(null, "he")).toBe("—");
    expect(formatDurationLimit(0, "en")).toBe("Up to 0 min");
    expect(explainDurations(a, "he")).toBe(
      "בקו A, מחצית מהנסיעות ארכו עד 14 דק' (P50). כ־9 מתוך 10 נסיעות ארכו עד 18 דק' (P90)."
    );
    expect(explainDurations(a, "en")).toContain("half of trips took 14 min or less");
    expect(explainDurations({ ...a, p90_min: null }, "he")).toBeNull();
  });

  test("compares both lines in plain language using the server's chosen line", () => {
    const { alternatives: [a, b], p90_advantage } = makeComparisonResponse();
    expect(
      formatTradeoff(
        { code: "faster_typical", line_key: 9002, minutes: 3, minutes_exact: 3 },
        { 9002: "B" },
        "en"
      )
    ).toBe("B usually saves 3 minutes.");
    expect(formatP90Advantage(p90_advantage, [b, a], "he")).toBe(
      "כ־9 מתוך 10 נסיעות בקו A ארכו עד 18 דק', לעומת 21 דק' בקו B."
    );
    expect(formatP90Advantage(p90_advantage, [a, b], "en")).toBe(
      "About 9 in 10 trips took 18 min or less on line A, compared with 21 min on line B."
    );
    expect(formatP90Advantage(p90_advantage, [a, { ...b, p90_min: null }], "he")).toBeNull();
    expect(formatP90Advantage(null, [a, b], "en")).toBeNull();
  });
});

describe("ComparisonStore async cancellation, stop swaps, weather fallback, and offline retry", () => {
  const stopOrigin: StopItem = { stop_key: 21472, name: "Azrieli Center", city: "Tel Aviv" };
  const stopDest: StopItem = { stop_key: 20353, name: "HaHagana Station", city: "Tel Aviv" };
  const stopOtherOrigin: StopItem = { stop_key: 1001, name: "Central Library", city: "Demo City" };

  test("changing the time clears selections, cancels late discovery and removes stale evidence", async () => {
    const candidates = makeCandidatesResponse(21472, 20353);
    let finish!: (response: CandidatesResponse) => void;
    const api: ComparisonApiClient = {
      discoverCandidates: jest.fn().mockResolvedValueOnce(candidates)
        .mockImplementationOnce(() => new Promise(resolve => { finish = resolve; })),
      compareRoutes: jest.fn().mockResolvedValue(makeComparisonResponse()),
      getExample: jest.fn(),
    };
    const store = new ComparisonStore({ api });
    store.setOrigin(stopOrigin);
    store.setDestination(stopDest);
    await store.loadCandidates();
    await store.submitComparison();
    expect(api.compareRoutes).toHaveBeenCalledWith(
      expect.objectContaining(candidates.effective_dates), expect.anything()
    );
    store.setBoardHour(9);
    expect(store.getState().result).toBeNull();
    expect(store.getState().selectedLineKeys).toEqual([]);
    expect(await store.retryLastComparison()).toBeNull();
    const pending = store.loadCandidates();
    store.setDayOffset(1);
    finish(candidates);
    await pending;
    expect(store.getState().candidatesResponse).toBeNull();
    expect(store.getState().isLoadingCandidates).toBe(false);
  });

  test("a demo keeps the real journey filters and never overwrites single-line evidence", async () => {
    const candidates = makeCandidatesResponse(21472, 20353);
    const api: ComparisonApiClient = {
      discoverCandidates: jest.fn().mockResolvedValue(candidates),
      compareRoutes: jest.fn(),
      getExample: jest.fn().mockResolvedValue(makeComparisonResponse({ source: "demo", fixture: "complete" })),
    };
    const store = new ComparisonStore({ api });
    store.setOrigin(stopOrigin);
    store.setDestination(stopDest);
    store.setWeekday("sun");
    await store.loadCandidates();
    const before = store.getState().form;
    await store.loadDemoExample("complete");
    expect(store.getState().form).toEqual(before);
    store.openSingleOptionEvidence(candidates.candidates[0]);
    expect(store.getState().result).toBeNull();
    expect(store.getState().singleOptionCandidate).toEqual(candidates.candidates[0]);
  });

  test("discards late/stale comparison response after switching preference", async () => {
    let resolveFirst!: (value: ComparisonResponse) => void;
    let firstAborted = false;

    const reliableRes = makeComparisonResponse({
      winner_line_key: 9001,
      request: { ...makeComparisonResponse().request, preference: "reliable" },
    });
    const fastestRes = makeComparisonResponse({
      winner_line_key: 9002,
      alternatives: [
        makeAlternative({ line_key: 9002, line_number: "B", score: 80, p50_min: 11, p90_min: 21 }),
        makeAlternative({ line_key: 9001, line_number: "A", score: 86, p50_min: 14, p90_min: 18 }),
      ],
      request: { ...makeComparisonResponse().request, preference: "fastest" },
    });

    const api: ComparisonApiClient = {
      discoverCandidates: jest.fn(),
      compareRoutes: jest.fn((payload, options) => {
        if (payload.preference === "reliable") {
          return new Promise<ComparisonResponse>((resolve) => {
            resolveFirst = resolve;
            options?.signal?.addEventListener("abort", () => {
              firstAborted = true;
            });
          });
        }
        return Promise.resolve(fastestRes);
      }),
      getExample: jest.fn(),
    };

    const store = new ComparisonStore({ api });
    store.setOrigin(stopOrigin);
    store.setDestination(stopDest);
    store.toggleSelectedLineKey(9001);
    store.toggleSelectedLineKey(9002);

    // Start slow "reliable" request, then switch immediately to "fastest".
    const p1 = store.submitComparison();
    store.setPreference("fastest");
    const pFast = store.submitComparison();

    await pFast;
    expect(firstAborted).toBe(true);
    expect(store.getState().result?.winner_line_key).toBe(9002);
    expect(store.getState().result?.alternatives[0].line_number).toBe("B");

    // Now resolve the stale first request late — it MUST be ignored!
    resolveFirst(reliableRes);
    await p1;
    expect(store.getState().result?.winner_line_key).toBe(9002);
    expect(store.getState().result?.request.preference).toBe("fastest");
  });

  test("changing origin clears destination & candidates and discards late candidate response", async () => {
    let resolveLateCandidates!: (value: CandidatesResponse) => void;
    const api: ComparisonApiClient = {
      discoverCandidates: jest.fn(
        () =>
          new Promise<CandidatesResponse>((resolve) => {
            resolveLateCandidates = resolve;
          })
      ),
      compareRoutes: jest.fn(),
      getExample: jest.fn(),
    };

    const store = new ComparisonStore({ api });
    store.setOrigin(stopOrigin);
    store.setDestination(stopDest);
    const pending = store.loadCandidates();

    // User switches origin before candidate lookup finishes.
    store.setOrigin(stopOtherOrigin);
    expect(store.getState().form.destination).toBeNull();
    expect(store.getState().candidatesResponse).toBeNull();
    expect(store.getState().selectedLineKeys).toEqual([]);

    // Late response arrives — must be discarded!
    resolveLateCandidates(makeCandidatesResponse(21472, 20353));
    await pending;
    expect(store.getState().candidatesResponse).toBeNull();
  });

  test("swapping stops clears stop-derived candidates and triggers fresh lookup", async () => {
    const discoverMock = jest.fn(async (payload) =>
      makeCandidatesResponse(payload.origin, payload.destination)
    );
    const api: ComparisonApiClient = {
      discoverCandidates: discoverMock,
      compareRoutes: jest.fn(),
      getExample: jest.fn(),
    };

    const store = new ComparisonStore({ api });
    store.setOrigin(stopOrigin);
    store.setDestination(stopDest);
    await store.loadCandidates();
    expect(store.getState().selectedLineKeys).toEqual([43959, 43399]);

    await store.swapStops();
    expect(store.getState().form.origin?.stop_key).toBe(20353);
    expect(store.getState().form.destination?.stop_key).toBe(21472);
    expect(discoverMock).toHaveBeenLastCalledWith(
      expect.objectContaining({ origin: 20353, destination: 21472 }),
      expect.anything()
    );
  });

  test("wet-weather unavailable fallback exposes banner and switching to all keeps effective dates fixed", async () => {
    const wetGapRes = makeComparisonResponse({
      status: "insufficient_evidence",
      winner_line_key: null,
      reasons: ["too_few_wet_dates"],
      request: { ...makeComparisonResponse().request, weather: "wet" },
      shared_dates: ["2026-11-10", "2026-11-24"],
      alternatives: [
        makeAlternative({ line_key: 9001, line_number: "A", score: null, p50_min: null, p90_min: null }),
        makeAlternative({ line_key: 9002, line_number: "B", score: null, p50_min: null, p90_min: null }),
      ],
      all_weather_fallback: {
        status: "ok",
        winner_line_key: 9001,
        tradeoff: null,
        shared_dates: ["2026-11-03", "2026-11-10", "2026-11-17", "2026-11-24", "2026-12-01"],
        reasons: [],
        alternatives: makeComparisonResponse().alternatives,
      },
    });
    const allWeatherRes = makeComparisonResponse();

    const compareMock = jest
      .fn()
      .mockResolvedValueOnce(wetGapRes)
      .mockResolvedValueOnce(allWeatherRes);

    const api: ComparisonApiClient = {
      discoverCandidates: jest.fn(),
      compareRoutes: compareMock,
      getExample: jest.fn(),
    };

    const store = new ComparisonStore({ api });
    store.setOrigin(stopOrigin);
    store.setDestination(stopDest);
    store.setWeather("wet");
    store.toggleSelectedLineKey(9001);
    store.toggleSelectedLineKey(9002);

    const first = await store.submitComparison();
    expect(first).not.toBeNull();
    const vm = deriveResultsViewModel(first!);
    expect(vm.showWetGapBanner).toBe(true);

    // Explicit rider action: "Show all conditions"
    await store.switchWeather("all");
    expect(compareMock).toHaveBeenLastCalledWith(
      expect.objectContaining({
        weather: "all",
        history_from: "2026-11-03",
        history_to: "2026-12-01",
        weekday: "tue",
        board_hour: 8,
        preference: "reliable",
      }),
      expect.anything()
    );
    expect(store.getState().result?.status).toBe("ok");
  });

  test("offline failure preserves previous result with its own filters & timestamp, and retry recovers", async () => {
    const initialRes = makeComparisonResponse();
    const fastestRes = makeComparisonResponse({
      winner_line_key: 9002,
      request: { ...makeComparisonResponse().request, preference: "fastest" },
    });

    const compareMock = jest
      .fn()
      .mockResolvedValueOnce(initialRes)
      .mockRejectedValueOnce(
        new ApiClientError({
          kind: "network",
          status: null,
          code: "network_error",
          detail: "Offline",
        })
      )
      .mockResolvedValueOnce(fastestRes);

    const api: ComparisonApiClient = {
      discoverCandidates: jest.fn(),
      compareRoutes: compareMock,
      getExample: jest.fn(),
    };

    const store = new ComparisonStore({
      api,
      now: () => "2026-12-27T10:00:00.000Z",
    });
    store.setOrigin(stopOrigin);
    store.setDestination(stopDest);
    store.toggleSelectedLineKey(9001);
    store.toggleSelectedLineKey(9002);

    await store.submitComparison();
    expect(store.getState().result?.winner_line_key).toBe(9001);

    // Switch preference while offline -> fails
    await store.switchPreference("fastest");
    const failedState = store.getState();
    expect(failedState.result).toBeNull();
    expect(failedState.comparisonError?.kind).toBe("network");
    expect(failedState.previousResult).not.toBeNull();
    expect(failedState.previousResult?.preference).toBe("reliable");
    expect(failedState.previousResult?.fetchedAtIso).toBe("2026-12-27T10:00:00.000Z");
    expect(failedState.previousResult?.result.winner_line_key).toBe(9001);

    // Retry succeeds cleanly and clears previousResult snapshot
    await store.retryLastComparison();
    const recoveredState = store.getState();
    expect(recoveredState.comparisonError).toBeNull();
    expect(recoveredState.previousResult).toBeNull();
    expect(recoveredState.result?.winner_line_key).toBe(9002);
    expect(recoveredState.result?.request.preference).toBe("fastest");
  });
});


test("boarding times keep their reading order in Hebrew", () => {
  expect(formatHourWindow(8, 0, "he")).toContain("\u206608:00–08:59\u2069");
  expect(formatHourWindow(8, 0, "en")).toContain("08:00–08:59");
});

describe("Bilingual complete & sparse example flows (Hebrew and English)", () => {
  const completeReliable = makeComparisonResponse({
    source: "demo",
    fixture: "complete",
    status: "ok",
    winner_line_key: 9001,
    tradeoff: {
      code: "faster_typical",
      line_key: 9002,
      minutes: 3,
      minutes_exact: 3,
    },
    p90_advantage: {
      line_key: 9001,
      minutes: 3,
      minutes_exact: 3,
    },
    alternatives: [
      makeAlternative({
        line_key: 9001,
        line_number: "A",
        score: 86,
        score_raw: 85.5,
        p50_min: 14,
        p90_min: 18,
      }),
      makeAlternative({
        line_key: 9002,
        line_number: "B",
        score: 80,
        score_raw: 80,
        p50_min: 11,
        p90_min: 21,
      }),
    ],
  });

  const completeFastest = makeComparisonResponse({
    source: "demo",
    fixture: "complete",
    status: "ok",
    winner_line_key: 9002,
    request: { ...makeComparisonResponse().request, preference: "fastest" },
    tradeoff: {
      code: "more_consistent",
      line_key: 9001,
      points: 6,
      points_exact: 5.5,
    },
    p90_advantage: {
      line_key: 9001,
      minutes: 3,
      minutes_exact: 3,
    },
    alternatives: [
      makeAlternative({
        line_key: 9002,
        line_number: "B",
        score: 80,
        score_raw: 80,
        p50_min: 11,
        p90_min: 21,
      }),
      makeAlternative({
        line_key: 9001,
        line_number: "A",
        score: 86,
        score_raw: 85.5,
        p50_min: 14,
        p90_min: 18,
      }),
    ],
  });

  const sparseResponse = makeComparisonResponse({
    source: "demo",
    fixture: "sparse",
    status: "insufficient_evidence",
    winner_line_key: null,
    tradeoff: null,
    p90_advantage: null,
    shared_dates: ["2026-12-15", "2026-12-18"],
    reasons: ["too_few_dates", "too_few_destination_samples"],
    alternatives: [
      makeAlternative({
        line_key: 43959,
        line_number: "71",
        score: null,
        score_raw: null,
        p50_min: null,
        p90_min: null,
        valid_pairs: 6,
      }),
      makeAlternative({
        line_key: 43399,
        line_number: "83",
        score: null,
        score_raw: null,
        p50_min: null,
        p90_min: null,
        valid_pairs: 5,
      }),
    ],
  });

  test.each<Locale>(["he", "en"])(
    "complete flow switches reliable -> A and fastest -> B with localized copy (%s)",
    async (locale) => {
      const api: ComparisonApiClient = {
        discoverCandidates: jest.fn(),
        compareRoutes: jest.fn(),
        getExample: jest.fn(async (_name, params) =>
          params?.preference === "fastest" ? completeFastest : completeReliable
        ),
      };
      const store = new ComparisonStore({ api, initialLocale: locale });
      const t = getStrings(locale);
      expect(isRTL(locale)).toBe(locale === "he");

      const rel = await store.loadDemoExample("complete", {
        preference: "reliable",
        weather: "all",
      });
      expect(rel).not.toBeNull();
      const vmRel = deriveResultsViewModel(rel!);
      expect(vmRel.isDemo).toBe(true);
      expect(vmRel.hasWinner).toBe(true);
      expect(vmRel.rows.map((r) => r.alternative.line_number)).toEqual(["A", "B"]);
      expect(vmRel.rows[0].isHighlightedWinner).toBe(true);
      expect(vmRel.rows[1].isHighlightedWinner).toBe(false);

      const relHeadline = formatRecommendationHeadline("A", "reliable", locale);
      const relTradeoff = formatTradeoff(rel!.tradeoff, vmRel.lineLabelByKey, locale);
      const relP90 = formatP90Advantage(rel!.p90_advantage, rel!.alternatives, locale);
      const aExplain = explainDurations(rel!.alternatives[0], locale);

      if (locale === "he") {
        expect(t.scoreLabel).toBe("ציון אמינות");
        expect(relHeadline).toBe("לאמינות מרבית, קחו את קו A");
        expect(relTradeoff).toContain("קו B");
        expect(relP90).toContain("18 דק'");
        expect(aExplain).toContain("P50");
        expect(aExplain).toContain("P90");
        expect(t.demoBadge).toContain("הדגמה");
      } else {
        expect(t.scoreLabel).toBe("Reliability score");
        expect(relHeadline).toBe("Take A for reliability");
        expect(relTradeoff).toBe("B usually saves 3 minutes.");
        expect(relP90).toContain("18 min");
        expect(aExplain).toContain("P50");
        expect(aExplain).toContain("P90");
        expect(t.demoBadge).toBe("Demo data");
      }

      const fast = await store.switchPreference("fastest");
      expect(fast).not.toBeNull();
      const vmFast = deriveResultsViewModel(fast!);
      expect(vmFast.rows.map((r) => r.alternative.line_number)).toEqual(["B", "A"]);
      expect(vmFast.rows[0].isHighlightedWinner).toBe(true);
      expect(vmFast.rows[1].isHighlightedWinner).toBe(false);

      const fastHeadline = formatRecommendationHeadline("B", "fastest", locale);
      const fastTradeoff = formatTradeoff(fast!.tradeoff, vmFast.lineLabelByKey, locale);
      if (locale === "he") {
        expect(fastHeadline).toBe("קחו את קו B למהירות אופיינית");
        expect(fastTradeoff).toBe("ציון האמינות של קו A גבוה ב־6 נקודות.");
      } else {
        expect(fastHeadline).toBe("Take B for a faster typical trip");
        expect(fastTradeoff).toBe("A has a reliability score 6 points higher.");
      }
    }
  );

  test.each<Locale>(["he", "en"])(
    "sparse flow withholds winner, renders null scores/durations safely, and localizes reasons (%s)",
    async (locale) => {
      const api: ComparisonApiClient = {
        discoverCandidates: jest.fn(),
        compareRoutes: jest.fn(),
        getExample: jest.fn().mockResolvedValue(sparseResponse),
      };
      const store = new ComparisonStore({ api, initialLocale: locale });
      const t = getStrings(locale);

      const res = await store.loadDemoExample("sparse", {
        preference: "reliable",
        weather: "all",
      });
      expect(res).not.toBeNull();
      const vm = deriveResultsViewModel(res!);
      expect(vm.isDemo).toBe(true);
      expect(vm.hasWinner).toBe(false);
      expect(vm.isTie).toBe(false);
      expect(vm.rows.every((r) => !r.isHighlightedWinner)).toBe(true);

      for (const alt of res!.alternatives) {
        expect(formatScore(alt.score, locale)).toBe(
          locale === "he" ? "אין מספיק תצפיות" : "Too few observations"
        );
        expect(formatDurationLimit(alt.p50_min, locale)).toBe("—");
        expect(formatDurationLimit(alt.p90_min, locale)).toBe("—");
        expect(explainDurations(alt, locale)).toBeNull();
      }

      const translatedReasons = res!.reasons.map((code) => translateReasonCode(code, locale));
      if (locale === "he") {
        expect(t.insufficientEvidenceHeadline).toContain("אין מספיק נתונים");
        expect(translatedReasons[0]).toContain("4 תאריכים");
        expect(translatedReasons[1]).toContain("20 תצפיות");
      } else {
        expect(t.insufficientEvidenceHeadline).toContain("Too little evidence");
        expect(translatedReasons[0]).toContain("4 shared dates");
        expect(translatedReasons[1]).toContain("20 valid destination");
      }
    }
  );

  test.each<Locale>(["he", "en"])(
    "demo_disabled 404 sets demoNotice with localized banner copy (%s)",
    async (locale) => {
      const api: ComparisonApiClient = {
        discoverCandidates: jest.fn(),
        compareRoutes: jest.fn(),
        getExample: jest.fn().mockRejectedValue(
          new ApiClientError({
            kind: "demo_disabled",
            status: 404,
            code: "demo_disabled",
            detail: "Demo examples are disabled.",
          })
        ),
      };
      const store = new ComparisonStore({ api, initialLocale: locale });
      const res = await store.loadDemoExample("complete");
      expect(res).toBeNull();
      expect(store.getState().demoNotice).toBe("demo_disabled");
      expect(getStrings(locale).demoDisabledNotice.length).toBeGreaterThan(10);
    }
  );
});
