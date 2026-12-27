import React, { useState } from "react";
import { Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { useRouter } from "expo-router";
import { DemoBanner } from "../src/components/DemoBanner";
import { StopSearchInput } from "../src/components/StopSearchInput";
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
import type { DemoFixtureName, Preference, WeatherFilter } from "../src/types/comparison";

export default function CompareScreen() {
  const router = useRouter();
  const { state, store } = useComparison();
  const t = getStrings(state.locale);
  const rtl = isRTL(state.locale);
  const { form } = state;

  const [stopSyncToken, setStopSyncToken] = useState(0);

  const handleSwapStops = async () => {
    setStopSyncToken((token) => token + 1);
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
  const canFindLines =
    Boolean(form.origin && form.destination) &&
    !state.isLoadingCandidates &&
    !state.isLoadingComparison;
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
      <StopSearchInput
        label={t.originLabel}
        placeholder={t.originPlaceholder}
        selectedStop={form.origin}
        fieldErrorCode={state.fieldErrors.origin}
        locale={state.locale}
        syncToken={stopSyncToken}
        onSelectStop={(stop) => store.setOrigin(stop)}
        onClearStop={() => store.setOrigin(null)}
      />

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
      <StopSearchInput
        label={t.destinationLabel}
        placeholder={form.origin ? t.destinationPlaceholder : t.destinationNeedsOrigin}
        selectedStop={form.destination}
        originStopKey={form.origin?.stop_key}
        disabled={!form.origin}
        fieldErrorCode={state.fieldErrors.destination}
        locale={state.locale}
        syncToken={stopSyncToken}
        onSelectStop={(stop) => store.setDestination(stop)}
        onClearStop={() => store.setDestination(null)}
      />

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

            {candidatesResp.status === "no_history" ||
            candidatesResp.status === "choose_variant" ? (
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
            style={[styles.demoButton, state.isLoadingComparison ? styles.disabledButton : null]}
            accessibilityRole="button"
          >
            <Text style={styles.demoButtonText}>{t.demoCompleteLabel}</Text>
          </Pressable>

          <Pressable
            onPress={() => void handleRunDemo("sparse")}
            disabled={state.isLoadingComparison}
            style={[styles.demoButton, state.isLoadingComparison ? styles.disabledButton : null]}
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
