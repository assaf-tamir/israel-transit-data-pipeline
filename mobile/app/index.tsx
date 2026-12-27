import React, { useEffect, useRef, useState } from "react";
import {
  ActivityIndicator,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import { useRouter } from "expo-router";
import { DemoBanner } from "../src/components/DemoBanner";
import { useComparison } from "../src/context/ComparisonContext";
import {
  formatHourWindow,
  getPreferenceLabel,
  getStrings,
  getWeatherLabel,
  getWeekdayLabel,
  isRTL,
  translateReasonCode,
  translateValidationError,
  WEEKDAY_OPTIONS,
} from "../src/i18n/strings";
import { ApiClientError, searchStops } from "../src/lib/api";
import type {
  DemoFixtureName,
  Preference,
  StopItem,
  WeatherFilter,
} from "../src/types/comparison";

interface StopSearchState {
  query: string;
  items: StopItem[];
  nextOffset: number | null;
  loading: boolean;
  error: string | null;
  hasSearched: boolean;
}

const EMPTY_SEARCH: StopSearchState = {
  query: "",
  items: [],
  nextOffset: null,
  loading: false,
  error: null,
  hasSearched: false,
};

const STOP_DEBOUNCE_MS = 300;

export default function CompareScreen() {
  const router = useRouter();
  const { state, store } = useComparison();
  const t = getStrings(state.locale);
  const rtl = isRTL(state.locale);
  const { form } = state;

  const [originSearch, setOriginSearch] = useState<StopSearchState>(EMPTY_SEARCH);
  const [destSearch, setDestSearch] = useState<StopSearchState>(EMPTY_SEARCH);

  const originAbortRef = useRef<AbortController | null>(null);
  const destAbortRef = useRef<AbortController | null>(null);
  const originTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const destTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  function cancelSearch(kind: "origin" | "destination") {
    const timer = kind === "origin" ? originTimerRef : destTimerRef;
    const request = kind === "origin" ? originAbortRef : destAbortRef;
    if (timer.current) clearTimeout(timer.current);
    request.current?.abort();
    request.current = null;
  }

  useEffect(() => () => {
    cancelSearch("origin");
    cancelSearch("destination");
  }, []);

  const runStopSearch = async (
    kind: "origin" | "destination",
    q: string,
    offset: number,
    append: boolean
  ) => {
    const trimmed = q.trim();
    const setSearch = kind === "origin" ? setOriginSearch : setDestSearch;
    const abortRef = kind === "origin" ? originAbortRef : destAbortRef;

    abortRef.current?.abort();

    if (!trimmed) {
      setSearch((prev) => ({
        ...prev,
        items: [],
        nextOffset: null,
        loading: false,
        error: null,
        hasSearched: false,
      }));
      return;
    }

    if (kind === "destination" && !form.origin) {
      return;
    }

    const controller = new AbortController();
    abortRef.current = controller;

    setSearch((prev) => ({ ...prev, loading: true, error: null }));

    try {
      const response = await searchStops(
        {
          q: trimmed,
          origin: kind === "destination" ? form.origin?.stop_key : undefined,
          limit: 5,
          offset,
        },
        { signal: controller.signal }
      );

      if (abortRef.current !== controller) {
        return;
      }

      setSearch((prev) => ({
        ...prev,
        items: append ? [...prev.items, ...response.items] : response.items,
        nextOffset: response.next_offset,
        loading: false,
        error: null,
        hasSearched: true,
      }));
    } catch (err) {
      if (abortRef.current !== controller) {
        return;
      }
      if (err instanceof ApiClientError && err.kind === "aborted") {
        return;
      }
      const message =
        err instanceof ApiClientError && err.kind === "unavailable"
          ? t.errorUnavailableBody
          : err instanceof ApiClientError && err.kind === "timeout"
            ? t.errorTimeoutBody
            : t.errorNetworkBody;
      setSearch((prev) => ({
        ...prev,
        loading: false,
        error: message,
        hasSearched: true,
      }));
    }
  };

  const handleOriginQueryChange = (text: string) => {
    cancelSearch("origin");
    cancelSearch("destination");
    if (form.origin) store.setOrigin(null);
    setDestSearch(EMPTY_SEARCH);
    setOriginSearch({ ...EMPTY_SEARCH, query: text });
    originTimerRef.current = setTimeout(() => {
      void runStopSearch("origin", text, 0, false);
    }, STOP_DEBOUNCE_MS);
  };

  const handleDestQueryChange = (text: string) => {
    cancelSearch("destination");
    if (form.destination) store.setDestination(null);
    setDestSearch({ ...EMPTY_SEARCH, query: text });
    destTimerRef.current = setTimeout(() => {
      void runStopSearch("destination", text, 0, false);
    }, STOP_DEBOUNCE_MS);
  };

  const handleSelectOrigin = (stop: StopItem) => {
    cancelSearch("origin");
    cancelSearch("destination");
    store.setOrigin(stop);
    setOriginSearch({
      query: `${stop.name} · ${stop.stop_key}`,
      items: [],
      nextOffset: null,
      loading: false,
      error: null,
      hasSearched: false,
    });
    // Changing origin clears destination and downstream search list.
    setDestSearch(EMPTY_SEARCH);
  };

  const handleSelectDestination = (stop: StopItem) => {
    cancelSearch("destination");
    store.setDestination(stop);
    setDestSearch({
      query: `${stop.name} · ${stop.stop_key}`,
      items: [],
      nextOffset: null,
      loading: false,
      error: null,
      hasSearched: false,
    });
  };

  const handleSwapStops = async () => {
    cancelSearch("origin");
    cancelSearch("destination");
    const prevOrigin = form.origin;
    const prevDest = form.destination;
    setOriginSearch({
      ...EMPTY_SEARCH,
      query: prevDest ? `${prevDest.name} · ${prevDest.stop_key}` : "",
    });
    setDestSearch({
      ...EMPTY_SEARCH,
      query: prevOrigin ? `${prevOrigin.name} · ${prevOrigin.stop_key}` : "",
    });
    await store.swapStops();
  };

  const handleFindLines = async () => {
    await store.loadCandidates();
  };

  const handleCompare = async () => {
    const res = await store.submitComparison();
    if (res) {
      router.push("/results");
    }
  };

  const handleOpenSingleEvidence = () => {
    if (state.singleOptionCandidate) {
      store.openSingleOptionEvidence(state.singleOptionCandidate);
      router.push("/evidence");
    }
  };

  const handleRunDemo = async (fixture: DemoFixtureName) => {
    const res = await store.loadDemoExample(fixture, { weather: "all" });
    if (res) {
      router.push("/results");
    }
  };

  const candidatesResp = state.candidatesResponse;
  const canFindLines = Boolean(form.origin && form.destination) && !state.isLoadingCandidates && !state.isLoadingComparison;
  const canCompare =
    Boolean(form.origin && form.destination) &&
    state.selectedLineKeys.length === 2 &&
    !state.isLoadingCandidates &&
    !state.isLoadingComparison;

  return (
    <ScrollView
      style={styles.screen}
      contentContainerStyle={styles.content}
      keyboardShouldPersistTaps="handled"
    >
      <DemoBanner
        visible={state.result?.source === "demo"}
        fixture={state.result?.fixture}
        locale={state.locale}
      />

      {/* Origin Stop */}
      <View style={styles.section}>
        <Text style={[styles.sectionLabel, rtl ? styles.textRtl : styles.textLtr]}>
          {t.originLabel}
        </Text>
        <TextInput
          value={originSearch.query}
          onChangeText={handleOriginQueryChange}
          placeholder={t.originPlaceholder}
          placeholderTextColor="#94a3b8"
          style={[
            styles.input,
            rtl ? styles.textRtl : styles.textLtr,
            state.fieldErrors.origin ? styles.inputError : null,
          ]}
          accessibilityLabel={t.originLabel}
        />
        {state.fieldErrors.origin ? (
          <Text style={[styles.errorText, rtl ? styles.textRtl : styles.textLtr]}>
            {translateValidationError(state.fieldErrors.origin, "", state.locale)}
          </Text>
        ) : null}

        {form.origin ? (
          <Text style={[styles.selectedStopChip, rtl ? styles.textRtl : styles.textLtr]}>
            {`${form.origin.name}${form.origin.city ? ` · ${form.origin.city}` : ""} · ${form.origin.stop_key}`}
          </Text>
        ) : null}

        {originSearch.loading ? (
          <View style={[styles.inlineLoading, rtl ? styles.rowRtl : styles.rowLtr]}>
            <ActivityIndicator size="small" color="#0f766e" />
            <Text style={styles.mutedText}>{t.searchingStops}</Text>
          </View>
        ) : null}

        {originSearch.error ? (
          <Text style={[styles.errorText, rtl ? styles.textRtl : styles.textLtr]}>
            {originSearch.error}
          </Text>
        ) : null}

        {originSearch.items.length > 0 ? (
          <View style={styles.resultsList}>
            {originSearch.items.map((stop) => (
              <Pressable
                key={stop.stop_key}
                onPress={() => handleSelectOrigin(stop)}
                style={styles.stopRow}
                accessibilityRole="button"
                accessibilityLabel={`${stop.name}, ${stop.city}, ${stop.stop_key}`}
              >
                <Text style={[styles.stopName, rtl ? styles.textRtl : styles.textLtr]}>
                  {stop.name}
                </Text>
                <Text style={[styles.stopMeta, rtl ? styles.textRtl : styles.textLtr]}>
                  {`${stop.city ? `${stop.city} · ` : ""}${stop.stop_key}`}
                </Text>
              </Pressable>
            ))}
            {originSearch.nextOffset !== null ? (
              <Pressable
                onPress={() =>
                  void runStopSearch("origin", originSearch.query, originSearch.nextOffset ?? 0, true)
                }
                style={styles.loadMoreButton}
                accessibilityRole="button"
              >
                <Text style={styles.loadMoreText}>{t.loadMoreStops}</Text>
              </Pressable>
            ) : null}
          </View>
        ) : originSearch.hasSearched && !originSearch.loading && !originSearch.error ? (
          <Text style={[styles.mutedText, rtl ? styles.textRtl : styles.textLtr]}>
            {t.noStopsFound}
          </Text>
        ) : null}
      </View>

      {/* Swap Button */}
      <View style={[styles.swapRow, rtl ? styles.rowRtl : styles.rowLtr]}>
        <Pressable
          onPress={() => void handleSwapStops()}
          disabled={!form.origin && !form.destination}
          style={[
            styles.secondaryButton,
            !form.origin && !form.destination ? styles.disabledButton : null,
          ]}
          accessibilityRole="button"
          accessibilityLabel={t.swapStops}
        >
          <Text style={styles.secondaryButtonText}>{`⇅ ${t.swapStops}`}</Text>
        </Pressable>
        <Text style={[styles.swapHint, rtl ? styles.textRtl : styles.textLtr]}>
          {t.swapStopsHint}
        </Text>
      </View>

      {/* Destination Stop (downstream-only) */}
      <View style={styles.section}>
        <Text style={[styles.sectionLabel, rtl ? styles.textRtl : styles.textLtr]}>
          {t.destinationLabel}
        </Text>
        <TextInput
          value={destSearch.query}
          onChangeText={handleDestQueryChange}
          editable={Boolean(form.origin)}
          placeholder={form.origin ? t.destinationPlaceholder : t.destinationNeedsOrigin}
          placeholderTextColor="#94a3b8"
          style={[
            styles.input,
            !form.origin ? styles.inputDisabled : null,
            rtl ? styles.textRtl : styles.textLtr,
            state.fieldErrors.destination ? styles.inputError : null,
          ]}
          accessibilityLabel={t.destinationLabel}
        />
        {state.fieldErrors.destination ? (
          <Text style={[styles.errorText, rtl ? styles.textRtl : styles.textLtr]}>
            {translateValidationError(state.fieldErrors.destination, "", state.locale)}
          </Text>
        ) : null}

        {form.destination ? (
          <Text style={[styles.selectedStopChip, rtl ? styles.textRtl : styles.textLtr]}>
            {`${form.destination.name}${form.destination.city ? ` · ${form.destination.city}` : ""} · ${form.destination.stop_key}`}
          </Text>
        ) : null}

        {destSearch.loading ? (
          <View style={[styles.inlineLoading, rtl ? styles.rowRtl : styles.rowLtr]}>
            <ActivityIndicator size="small" color="#0f766e" />
            <Text style={styles.mutedText}>{t.searchingStops}</Text>
          </View>
        ) : null}

        {destSearch.error ? (
          <Text style={[styles.errorText, rtl ? styles.textRtl : styles.textLtr]}>
            {destSearch.error}
          </Text>
        ) : null}

        {destSearch.items.length > 0 ? (
          <View style={styles.resultsList}>
            {destSearch.items.map((stop) => (
              <Pressable
                key={stop.stop_key}
                onPress={() => handleSelectDestination(stop)}
                style={styles.stopRow}
                accessibilityRole="button"
                accessibilityLabel={`${stop.name}, ${stop.city}, ${stop.stop_key}`}
              >
                <Text style={[styles.stopName, rtl ? styles.textRtl : styles.textLtr]}>
                  {stop.name}
                </Text>
                <Text style={[styles.stopMeta, rtl ? styles.textRtl : styles.textLtr]}>
                  {`${stop.city ? `${stop.city} · ` : ""}${stop.stop_key}`}
                </Text>
              </Pressable>
            ))}
            {destSearch.nextOffset !== null ? (
              <Pressable
                onPress={() =>
                  void runStopSearch(
                    "destination",
                    destSearch.query,
                    destSearch.nextOffset ?? 0,
                    true
                  )
                }
                style={styles.loadMoreButton}
                accessibilityRole="button"
              >
                <Text style={styles.loadMoreText}>{t.loadMoreStops}</Text>
              </Pressable>
            ) : null}
          </View>
        ) : destSearch.hasSearched && !destSearch.loading && !destSearch.error ? (
          <Text style={[styles.mutedText, rtl ? styles.textRtl : styles.textLtr]}>
            {t.noStopsFound}
          </Text>
        ) : null}
      </View>

      {/* Weekday Selector */}
      <View style={styles.section}>
        <Text style={[styles.sectionLabel, rtl ? styles.textRtl : styles.textLtr]}>
          {t.weekdayLabel}
        </Text>
        <View style={[styles.chipWrap, rtl ? styles.rowRtl : styles.rowLtr]}>
          {WEEKDAY_OPTIONS.map((day) => {
            const active = form.weekday === day;
            return (
              <Pressable
                key={day}
                onPress={() => store.setWeekday(day)}
                style={[styles.chip, active ? styles.chipActive : null]}
                accessibilityRole="button"
                accessibilityState={{ selected: active }}
              >
                <Text style={[styles.chipText, active ? styles.chipTextActive : null]}>
                  {getWeekdayLabel(day, state.locale)}
                </Text>
              </Pressable>
            );
          })}
        </View>
      </View>

      {/* Boarding Hour + Day Offset */}
      <View style={styles.section}>
        <Text style={[styles.sectionLabel, rtl ? styles.textRtl : styles.textLtr]}>
          {t.boardHourLabel}
        </Text>
        <Text style={[styles.hintText, rtl ? styles.textRtl : styles.textLtr]}>
          {t.boardHourHint}
        </Text>

        <View style={[styles.stepperRow, rtl ? styles.rowRtl : styles.rowLtr]}>
          <Pressable
            onPress={() => store.setBoardHour((form.boardHour + 23) % 24)}
            style={styles.stepperButton}
            accessibilityRole="button"
            accessibilityLabel={t.hourDecrementA11y}
          >
            <Text style={styles.stepperButtonText}>−</Text>
          </Pressable>
          <Text style={styles.hourDisplay}>
            {formatHourWindow(form.boardHour, form.dayOffset, state.locale)}
          </Text>
          <Pressable
            onPress={() => store.setBoardHour((form.boardHour + 1) % 24)}
            style={styles.stepperButton}
            accessibilityRole="button"
            accessibilityLabel={t.hourIncrementA11y}
          >
            <Text style={styles.stepperButtonText}>+</Text>
          </Pressable>
        </View>

        <Text style={[styles.subLabel, rtl ? styles.textRtl : styles.textLtr]}>
          {t.dayOffsetLabel}
        </Text>
        <View style={[styles.chipWrap, rtl ? styles.rowRtl : styles.rowLtr]}>
          {([0, 1] as const).map((offset) => {
            const active = form.dayOffset === offset;
            return (
              <Pressable
                key={offset}
                onPress={() => store.setDayOffset(offset)}
                style={[styles.chip, active ? styles.chipActive : null]}
                accessibilityRole="button"
                accessibilityState={{ selected: active }}
              >
                <Text style={[styles.chipText, active ? styles.chipTextActive : null]}>
                  {offset === 0 ? t.dayOffsetSame : t.dayOffsetAfterMidnight}
                </Text>
              </Pressable>
            );
          })}
        </View>
        <Text style={[styles.hintText, rtl ? styles.textRtl : styles.textLtr]}>
          {t.dayOffsetHint}
        </Text>
      </View>

      {/* Preference & Weather */}
      <View style={styles.section}>
        <Text style={[styles.sectionLabel, rtl ? styles.textRtl : styles.textLtr]}>
          {t.preferenceLabel}
        </Text>
        <View style={[styles.chipWrap, rtl ? styles.rowRtl : styles.rowLtr]}>
          {(["reliable", "fastest"] as Preference[]).map((pref) => {
            const active = form.preference === pref;
            return (
              <Pressable
                key={pref}
                onPress={() => store.setPreference(pref)}
                style={[styles.chip, active ? styles.chipActive : null]}
                accessibilityRole="button"
                accessibilityState={{ selected: active }}
              >
                <Text style={[styles.chipText, active ? styles.chipTextActive : null]}>
                  {getPreferenceLabel(pref, state.locale)}
                </Text>
              </Pressable>
            );
          })}
        </View>

        <Text style={[styles.subLabel, rtl ? styles.textRtl : styles.textLtr]}>
          {t.weatherLabel}
        </Text>
        <View style={[styles.chipWrap, rtl ? styles.rowRtl : styles.rowLtr]}>
          {(["all", "dry", "wet"] as WeatherFilter[]).map((wf) => {
            const active = form.weather === wf;
            return (
              <Pressable
                key={wf}
                onPress={() => store.setWeather(wf)}
                style={[styles.chip, active ? styles.chipActive : null]}
                accessibilityRole="button"
                accessibilityState={{ selected: active }}
              >
                <Text style={[styles.chipText, active ? styles.chipTextActive : null]}>
                  {getWeatherLabel(wf, state.locale)}
                </Text>
              </Pressable>
            );
          })}
        </View>
      </View>

      {/* Candidate Discovery & Confirmation */}
      <View style={styles.section}>
        <Pressable
          onPress={() => void handleFindLines()}
          disabled={!canFindLines}
          style={[styles.secondaryActionButton, !canFindLines ? styles.disabledButton : null]}
          accessibilityRole="button"
          accessibilityState={{ disabled: !canFindLines }}
        >
          <Text style={styles.secondaryActionText}>
            {state.isLoadingCandidates ? t.findingLines : t.findLinesButton}
          </Text>
        </Pressable>

        {state.candidatesError ? (
          <View style={styles.errorBox}>
            <Text style={[styles.errorText, rtl ? styles.textRtl : styles.textLtr]}>
              {state.candidatesError.kind === "validation"
                ? translateValidationError(
                    state.candidatesError.code,
                    state.candidatesError.detail,
                    state.locale
                  )
                : state.candidatesError.kind === "unavailable"
                  ? t.errorUnavailableBody
                  : t.errorNetworkBody}
            </Text>
          </View>
        ) : null}

        {candidatesResp ? (
          <View style={styles.candidatesBox}>
            <Text style={[styles.sectionLabel, rtl ? styles.textRtl : styles.textLtr]}>
              {t.candidatesSectionTitle}
            </Text>

            {candidatesResp.status === "no_history" || candidatesResp.status === "choose_variant" ? (
              <View>
                <Text style={[styles.mutedText, rtl ? styles.textRtl : styles.textLtr]}>
                  {candidatesResp.status === "no_history"
                    ? t.noHistoryHeadline
                    : t.chooseVariantHeadline}
                </Text>
                {candidatesResp.reasons.map((code) => (
                  <Text
                    key={code}
                    style={[styles.reasonBullet, rtl ? styles.textRtl : styles.textLtr]}
                  >
                    {`• ${translateReasonCode(code, state.locale)}`}
                  </Text>
                ))}
              </View>
            ) : null}

            {candidatesResp.status === "single_option" && candidatesResp.candidates.length === 1 ? (
              <View style={styles.singleOptionBox}>
                <Text style={[styles.bodyText, rtl ? styles.textRtl : styles.textLtr]}>
                  {t.singleOptionHeadline}
                </Text>
                <Text style={[styles.stopName, rtl ? styles.textRtl : styles.textLtr]}>
                  {`${t.linePrefix} ${candidatesResp.candidates[0].line_number} · ${candidatesResp.candidates[0].operator_name}`}
                </Text>
                <Text style={[styles.stopMeta, rtl ? styles.textRtl : styles.textLtr]}>
                  {candidatesResp.candidates[0].route_name}
                </Text>
                <Pressable
                  onPress={handleOpenSingleEvidence}
                  style={styles.secondaryActionButton}
                  accessibilityRole="button"
                >
                  <Text style={styles.secondaryActionText}>{t.openSingleEvidenceButton}</Text>
                </Pressable>
              </View>
            ) : null}

            {candidatesResp.candidates.length >= 2 ? (
              <View>
                {candidatesResp.candidates.length > 2 ? (
                  <Text style={[styles.hintText, rtl ? styles.textRtl : styles.textLtr]}>
                    {t.selectTwoLinesHint}
                  </Text>
                ) : null}

                {candidatesResp.candidates.map((cand) => {
                  const selected = state.selectedLineKeys.includes(cand.line_key);
                  return (
                    <Pressable
                      key={`${cand.operator_key}-${cand.line_key}`}
                      onPress={() => store.toggleSelectedLineKey(cand.line_key)}
                      style={[styles.candidateRow, selected ? styles.candidateRowSelected : null]}
                      accessibilityRole="checkbox"
                      accessibilityState={{ checked: selected }}
                    >
                      <Text style={[styles.stopName, rtl ? styles.textRtl : styles.textLtr]}>
                        {`${selected ? "✓ " : ""}${t.linePrefix} ${cand.line_number} · ${cand.operator_name}`}
                      </Text>
                      <Text style={[styles.stopMeta, rtl ? styles.textRtl : styles.textLtr]}>
                        {`${cand.route_name}${cand.route_direction ? ` · ${t.directionPrefix} ${cand.route_direction}` : ""}`}
                      </Text>
                      <Text style={[styles.stopMeta, rtl ? styles.textRtl : styles.textLtr]}>
                        {`${t.scheduledCountLabel}: ${cand.raw_planned} · ${t.availableDatesLabel}: ${cand.available_dates_count}`}
                      </Text>
                    </Pressable>
                  );
                })}
              </View>
            ) : null}
          </View>
        ) : null}

        {state.fieldErrors.line_keys ? (
          <Text style={[styles.errorText, rtl ? styles.textRtl : styles.textLtr]}>
            {translateValidationError(state.fieldErrors.line_keys, "", state.locale)}
          </Text>
        ) : null}

        <Pressable
          onPress={() => void handleCompare()}
          disabled={!canCompare}
          style={[styles.primaryButton, !canCompare ? styles.disabledButton : null]}
          accessibilityRole="button"
          accessibilityState={{ disabled: !canCompare }}
        >
          <Text style={styles.primaryButtonText}>
            {state.isLoadingComparison ? t.comparing : t.compareButton}
          </Text>
        </Pressable>

        {state.comparisonError && state.comparisonError.kind !== "demo_disabled" ? (
          <View style={styles.errorBox}>
            <Text style={[styles.errorText, rtl ? styles.textRtl : styles.textLtr]}>
              {state.comparisonError.kind === "validation"
                ? translateValidationError(
                    state.comparisonError.code,
                    state.comparisonError.detail,
                    state.locale
                  )
                : state.comparisonError.kind === "unavailable"
                  ? t.errorUnavailableBody
                  : state.comparisonError.kind === "timeout"
                    ? t.errorTimeoutBody
                    : t.errorNetworkBody}
            </Text>
          </View>
        ) : null}
      </View>

      {/* Quick Demo Buttons */}
      <View style={styles.demoSection}>
        <Text style={[styles.sectionLabel, rtl ? styles.textRtl : styles.textLtr]}>
          {t.demoSectionTitle}
        </Text>
        <Text style={[styles.hintText, rtl ? styles.textRtl : styles.textLtr]}>
          {t.demoSectionHint}
        </Text>

        {state.demoNotice === "demo_disabled" ? (
          <View style={styles.noticeBox}>
            <Text style={[styles.noticeText, rtl ? styles.textRtl : styles.textLtr]}>
              {t.demoDisabledNotice}
            </Text>
          </View>
        ) : null}

        <View style={styles.demoButtonsColumn}>
          <Pressable
            onPress={() => void handleRunDemo("complete")}
            disabled={state.isLoadingComparison}
            style={[
              styles.demoButton,
              state.isLoadingComparison ? styles.disabledButton : null,
            ]}
            accessibilityRole="button"
          >
            <Text style={styles.demoButtonText}>{t.demoCompleteLabel}</Text>
          </Pressable>

          <Pressable
            onPress={() => void handleRunDemo("sparse")}
            disabled={state.isLoadingComparison}
            style={[
              styles.demoButton,
              state.isLoadingComparison ? styles.disabledButton : null,
            ]}
            accessibilityRole="button"
          >
            <Text style={styles.demoButtonText}>{t.demoSparseLabel}</Text>
          </Pressable>
        </View>
      </View>
    </ScrollView>
  );
}

const styles = StyleSheet.create({
  screen: {
    flex: 1,
    backgroundColor: "#f8fafc",
  },
  content: {
    padding: 16,
    paddingBottom: 40,
  },
  section: {
    backgroundColor: "#ffffff",
    borderRadius: 12,
    padding: 14,
    marginBottom: 14,
    borderWidth: 1,
    borderColor: "#e2e8f0",
  },
  sectionLabel: {
    fontSize: 15,
    fontWeight: "700",
    color: "#0f172a",
    marginBottom: 6,
  },
  subLabel: {
    fontSize: 14,
    fontWeight: "600",
    color: "#334155",
    marginTop: 12,
    marginBottom: 6,
  },
  hintText: {
    fontSize: 12,
    color: "#64748b",
    marginBottom: 8,
  },
  bodyText: {
    fontSize: 14,
    color: "#1e293b",
    marginBottom: 6,
  },
  mutedText: {
    fontSize: 13,
    color: "#64748b",
    marginTop: 6,
  },
  input: {
    borderWidth: 1,
    borderColor: "#cbd5e1",
    borderRadius: 10,
    paddingHorizontal: 12,
    paddingVertical: 10,
    fontSize: 15,
    color: "#0f172a",
    backgroundColor: "#ffffff",
  },
  inputDisabled: {
    backgroundColor: "#f1f5f9",
    color: "#94a3b8",
  },
  inputError: {
    borderColor: "#dc2626",
  },
  selectedStopChip: {
    marginTop: 8,
    paddingHorizontal: 10,
    paddingVertical: 6,
    borderRadius: 8,
    backgroundColor: "#f0fdfa",
    color: "#115e59",
    fontSize: 13,
    fontWeight: "600",
  },
  inlineLoading: {
    alignItems: "center",
    gap: 8,
    marginTop: 8,
  },
  resultsList: {
    marginTop: 8,
    borderWidth: 1,
    borderColor: "#e2e8f0",
    borderRadius: 10,
    overflow: "hidden",
  },
  stopRow: {
    padding: 10,
    borderBottomWidth: 1,
    borderBottomColor: "#f1f5f9",
    backgroundColor: "#ffffff",
  },
  stopName: {
    fontSize: 14,
    fontWeight: "600",
    color: "#0f172a",
  },
  stopMeta: {
    fontSize: 12,
    color: "#64748b",
    marginTop: 2,
  },
  loadMoreButton: {
    padding: 10,
    alignItems: "center",
    backgroundColor: "#f8fafc",
  },
  loadMoreText: {
    fontSize: 13,
    fontWeight: "600",
    color: "#0f766e",
  },
  swapRow: {
    alignItems: "center",
    gap: 10,
    marginBottom: 14,
  },
  swapHint: {
    flex: 1,
    fontSize: 12,
    color: "#64748b",
  },
  secondaryButton: {
    backgroundColor: "#ffffff",
    borderWidth: 1,
    borderColor: "#0f766e",
    borderRadius: 10,
    paddingHorizontal: 12,
    paddingVertical: 8,
  },
  secondaryButtonText: {
    color: "#0f766e",
    fontSize: 13,
    fontWeight: "700",
  },
  chipWrap: {
    flexWrap: "wrap",
    gap: 8,
  },
  chip: {
    borderWidth: 1,
    borderColor: "#cbd5e1",
    borderRadius: 999,
    paddingHorizontal: 12,
    paddingVertical: 7,
    backgroundColor: "#ffffff",
  },
  chipActive: {
    backgroundColor: "#0f766e",
    borderColor: "#0f766e",
  },
  chipText: {
    fontSize: 13,
    fontWeight: "600",
    color: "#334155",
  },
  chipTextActive: {
    color: "#ffffff",
  },
  stepperRow: {
    alignItems: "center",
    justifyContent: "space-between",
    gap: 10,
    marginTop: 4,
  },
  stepperButton: {
    width: 44,
    height: 44,
    borderRadius: 10,
    backgroundColor: "#e2e8f0",
    alignItems: "center",
    justifyContent: "center",
  },
  stepperButtonText: {
    fontSize: 22,
    fontWeight: "700",
    color: "#0f172a",
  },
  hourDisplay: {
    flex: 1,
    textAlign: "center",
    fontSize: 14,
    fontWeight: "700",
    color: "#0f172a",
  },
  secondaryActionButton: {
    backgroundColor: "#f0fdfa",
    borderWidth: 1.5,
    borderColor: "#0f766e",
    borderRadius: 10,
    paddingVertical: 12,
    alignItems: "center",
    marginBottom: 10,
  },
  secondaryActionText: {
    color: "#0f766e",
    fontSize: 15,
    fontWeight: "700",
  },
  primaryButton: {
    backgroundColor: "#0f766e",
    borderRadius: 10,
    paddingVertical: 14,
    alignItems: "center",
    marginTop: 8,
  },
  primaryButtonText: {
    color: "#ffffff",
    fontSize: 16,
    fontWeight: "700",
  },
  disabledButton: {
    opacity: 0.45,
  },
  candidatesBox: {
    marginTop: 8,
    marginBottom: 8,
  },
  singleOptionBox: {
    padding: 10,
    borderRadius: 10,
    backgroundColor: "#f8fafc",
    borderWidth: 1,
    borderColor: "#cbd5e1",
    gap: 6,
  },
  candidateRow: {
    padding: 12,
    borderRadius: 10,
    borderWidth: 1.5,
    borderColor: "#cbd5e1",
    marginBottom: 8,
    backgroundColor: "#ffffff",
  },
  candidateRowSelected: {
    borderColor: "#0f766e",
    backgroundColor: "#f0fdfa",
  },
  reasonBullet: {
    fontSize: 13,
    color: "#475569",
    marginTop: 4,
  },
  errorBox: {
    marginTop: 8,
    padding: 10,
    borderRadius: 8,
    backgroundColor: "#fef2f2",
    borderWidth: 1,
    borderColor: "#fca5a5",
  },
  errorText: {
    fontSize: 13,
    color: "#991b1b",
    marginTop: 4,
  },
  demoSection: {
    backgroundColor: "#fffbeb",
    borderRadius: 12,
    padding: 14,
    borderWidth: 1,
    borderColor: "#fcd34d",
  },
  demoButtonsColumn: {
    gap: 8,
    marginTop: 6,
  },
  demoButton: {
    backgroundColor: "#ffffff",
    borderWidth: 1,
    borderColor: "#d97706",
    borderRadius: 10,
    paddingVertical: 12,
    paddingHorizontal: 14,
    alignItems: "center",
  },
  demoButtonText: {
    color: "#92400e",
    fontSize: 14,
    fontWeight: "700",
  },
  noticeBox: {
    backgroundColor: "#fef3c7",
    borderRadius: 8,
    padding: 10,
    marginBottom: 8,
    borderWidth: 1,
    borderColor: "#f59e0b",
  },
  noticeText: {
    color: "#78350f",
    fontSize: 13,
    fontWeight: "600",
  },
  rowLtr: {
    flexDirection: "row",
  },
  rowRtl: {
    flexDirection: "row-reverse",
  },
  textLtr: {
    textAlign: "left",
    writingDirection: "ltr",
  },
  textRtl: {
    textAlign: "right",
    writingDirection: "rtl",
  },
});
