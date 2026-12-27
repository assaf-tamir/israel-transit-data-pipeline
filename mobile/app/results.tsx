import React from "react";
import {
  ActivityIndicator,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  View,
} from "react-native";
import { useRouter } from "expo-router";
import { AlternativeCard } from "../src/components/AlternativeCard";
import { DemoBanner } from "../src/components/DemoBanner";
import { deriveResultsViewModel, useComparison } from "../src/context/ComparisonContext";
import {
  formatHourWindow,
  formatP90Advantage,
  formatRecommendationHeadline,
  formatTradeoff,
  getPreferenceLabel,
  getStrings,
  getWeatherLabel,
  getWeekdayLabel,
  isRTL,
  translateReasonCode,
  translateValidationError,
} from "../src/i18n/strings";
import type { Preference, WeatherFilter } from "../src/types/comparison";

export default function ResultsScreen() {
  const router = useRouter();
  const { state, store } = useComparison();
  const t = getStrings(state.locale);
  const rtl = isRTL(state.locale);

  const result = state.result;
  const previous = state.previousResult;
  const err = state.comparisonError;

  const renderErrorBody = () => {
    if (!err) return t.errorGenericBody;
    if (err.kind === "validation") {
      return translateValidationError(err.code, err.detail, state.locale);
    }
    if (err.kind === "unavailable") return t.errorUnavailableBody;
    if (err.kind === "timeout") return t.errorTimeoutBody;
    if (err.kind === "network") return t.errorNetworkBody;
    return t.errorGenericBody;
  };

  if (!result && !err && !state.isLoadingComparison) {
    return (
      <View style={styles.emptyState}>
        <Text style={[styles.emptyText, rtl ? styles.textRtl : styles.textLtr]}>
          {t.noActiveResult}
        </Text>
        <Pressable
          onPress={() => router.replace("/")}
          style={styles.primaryButton}
          accessibilityRole="button"
        >
          <Text style={styles.primaryButtonText}>{t.returnHomeButton}</Text>
        </Pressable>
      </View>
    );
  }

  const stopLabel = (key: number) => {
    const stop = [state.form.origin, state.form.destination].find(s => s?.stop_key === key);
    return stop && result?.source === "warehouse" ? `${stop.name} · ${key}` : String(key);
  };
  const vm = result ? deriveResultsViewModel(result) : null;
  const winnerLabel =
    result && vm?.hasWinner && result.winner_line_key !== null
      ? vm.lineLabelByKey[result.winner_line_key] ?? String(result.winner_line_key)
      : null;

  const tradeoffText =
    result && vm
      ? formatTradeoff(result.tradeoff, vm.lineLabelByKey, state.locale)
      : null;
  const p90AdvantageText =
    result && vm
      ? formatP90Advantage(result.p90_advantage, result.alternatives, state.locale)
      : null;

  const currentPreference = result?.request.preference ?? state.form.preference;
  const currentWeather = result?.request.weather ?? state.form.weather;

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <DemoBanner
        visible={Boolean(vm?.isDemo)}
        fixture={result?.fixture}
        locale={state.locale}
      />

      {state.isLoadingComparison ? (
        <View style={[styles.loadingBanner, rtl ? styles.rowRtl : styles.rowLtr]}>
          <ActivityIndicator size="small" color="#0f766e" />
          <Text style={styles.loadingText}>{t.loadingResults}</Text>
        </View>
      ) : null}

      {/* Error & Retry view */}
      {err ? (
        <View style={styles.errorCard}>
          <Text style={[styles.errorTitle, rtl ? styles.textRtl : styles.textLtr]}>
            {t.errorLoadFailedTitle}
          </Text>
          <Text style={[styles.errorBody, rtl ? styles.textRtl : styles.textLtr]}>
            {renderErrorBody()}
          </Text>
          <View style={[styles.actionRow, rtl ? styles.rowRtl : styles.rowLtr]}>
            <Pressable
              onPress={() => void store.retryLastComparison()}
              disabled={state.isLoadingComparison}
              style={[
                styles.primaryButtonInline,
                state.isLoadingComparison ? styles.disabledButton : null,
              ]}
              accessibilityRole="button"
            >
              <Text style={styles.primaryButtonText}>{t.retryButton}</Text>
            </Pressable>
            <Pressable
              onPress={() => router.back()}
              style={styles.secondaryButtonInline}
              accessibilityRole="button"
            >
              <Text style={styles.secondaryButtonText}>{t.editSelectionButton}</Text>
            </Pressable>
          </View>
        </View>
      ) : null}

      {/* Previous result snapshot when a newer request failed — strictly tagged with its own filters & timestamp */}
      {!result && previous ? (
        <View style={styles.previousCard}>
          <Text style={[styles.previousBannerText, rtl ? styles.textRtl : styles.textLtr]}>
            {t.previousResultBanner}
          </Text>
          <Text style={[styles.metaLine, rtl ? styles.textRtl : styles.textLtr]}>
            {`${previous.originLabel} → ${previous.destinationLabel}`}
          </Text>
          <Text style={[styles.metaLine, rtl ? styles.textRtl : styles.textLtr]}>
            {`${getWeekdayLabel(previous.weekday, state.locale)} · ${formatHourWindow(
              previous.boardHour,
              previous.dayOffset,
              state.locale
            )}`}
          </Text>
          <Text style={[styles.metaLine, rtl ? styles.textRtl : styles.textLtr]}>
            {`${getPreferenceLabel(previous.preference, state.locale)} · ${getWeatherLabel(
              previous.weather,
              state.locale
            )} · ${t.previousResultTimestampLabel}: ${previous.fetchedAtIso}`}
          </Text>
          <View style={styles.previousList}>
            {deriveResultsViewModel(previous.result).rows.map((row) => (
              <AlternativeCard
                key={`prev-${row.alternative.operator_key}-${row.alternative.line_key}`}
                alternative={row.alternative}
                isHighlightedWinner={row.isHighlightedWinner}
                isTie={row.isTie}
                locale={state.locale}
              />
            ))}
          </View>
        </View>
      ) : null}

      {/* Active Result */}
      {result && vm ? (
        <>
          <View style={styles.summaryCard}>
            <Text style={[styles.metaLine, rtl ? styles.textRtl : styles.textLtr]}>
              {`${stopLabel(result.request.origin)} ${rtl ? "←" : "→"} ${stopLabel(result.request.destination)}`}
            </Text>
            <View style={[styles.badgeRow, rtl ? styles.rowRtl : styles.rowLtr]}>
              <View style={styles.tagPill}>
                <Text style={styles.tagPillText}>{t.historicalBadge}</Text>
              </View>
              <Text style={[styles.metaDateText, rtl ? styles.textRtl : styles.textLtr]}>
                {`\u2066${result.effective_dates.history_from} – ${result.effective_dates.history_to}\u2069 · ${result.shared_dates.length} ${t.sharedDaysSuffix}`}
              </Text>
            </View>

            <Text style={[styles.metaLine, rtl ? styles.textRtl : styles.textLtr]}>
              {`${getWeekdayLabel(result.request.weekday, state.locale)} · ${formatHourWindow(
                result.request.board_hour,
                result.request.day_offset,
                state.locale
              )}`}
            </Text>

            {vm.isStale ? (
              <View style={styles.warningBox}>
                <Text style={[styles.warningText, rtl ? styles.textRtl : styles.textLtr]}>
                  {t.staleHistoryWarning}
                </Text>
              </View>
            ) : null}

            {/* Status Headline */}
            {result.status === "ok" && winnerLabel ? (
              <View style={styles.headlineBox}>
                <Text style={[styles.headline, rtl ? styles.textRtl : styles.textLtr]}>
                  {formatRecommendationHeadline(winnerLabel, result.request.preference, state.locale)}
                </Text>
                {result.close_margin ? (
                  <Text style={[styles.subBody, rtl ? styles.textRtl : styles.textLtr]}>
                    {t.closeMarginNote}
                  </Text>
                ) : null}
                {tradeoffText ? (
                  <Text style={[styles.subBody, rtl ? styles.textRtl : styles.textLtr]}>
                    {tradeoffText}
                  </Text>
                ) : null}
                {p90AdvantageText ? (
                  <Text style={[styles.subBody, rtl ? styles.textRtl : styles.textLtr]}>
                    {p90AdvantageText}
                  </Text>
                ) : null}
              </View>
            ) : null}

            {result.status === "tie" ? (
              <View style={styles.headlineBox}>
                <Text style={[styles.headline, rtl ? styles.textRtl : styles.textLtr]}>
                  {t.tieHeadline}
                </Text>
                <Text style={[styles.subBody, rtl ? styles.textRtl : styles.textLtr]}>
                  {t.tieSubtext}
                </Text>
                {p90AdvantageText ? (
                  <Text style={[styles.subBody, rtl ? styles.textRtl : styles.textLtr]}>
                    {p90AdvantageText}
                  </Text>
                ) : null}
              </View>
            ) : null}

            {result.status === "insufficient_evidence" ||
            result.status === "no_history" ||
            result.status === "single_option" ||
            result.status === "choose_variant" ? (
              <View style={styles.headlineBox}>
                <Text style={[styles.headline, rtl ? styles.textRtl : styles.textLtr]}>
                  {result.status === "no_history"
                    ? t.noHistoryHeadline
                    : result.status === "single_option"
                      ? t.singleOptionHeadline
                      : result.status === "choose_variant"
                        ? t.chooseVariantHeadline
                        : t.insufficientEvidenceHeadline}
                </Text>
                {result.reasons.map((code) => (
                  <Text
                    key={code}
                    style={[styles.reasonText, rtl ? styles.textRtl : styles.textLtr]}
                  >
                    {`• ${translateReasonCode(code, state.locale)}`}
                  </Text>
                ))}
              </View>
            ) : null}
          </View>

          {/* Wet/Dry Weather Gap Banner with explicit "Show all conditions" button */}
          {vm.showWetGapBanner ? (
            <View style={styles.weatherGapBanner}>
              <Text style={[styles.weatherGapTitle, rtl ? styles.textRtl : styles.textLtr]}>
                {t.weatherGapBannerTitle}
              </Text>
              {result.all_weather_fallback ? (
                <Text style={[styles.weatherGapBody, rtl ? styles.textRtl : styles.textLtr]}>
                  {`${t.weatherFallbackSummaryPrefix} (${result.all_weather_fallback.shared_dates.length} ${t.sharedDaysSuffix}).`}
                </Text>
              ) : null}
              <Pressable
                onPress={() => void store.switchWeather("all")}
                disabled={state.isLoadingComparison}
                style={[
                  styles.weatherSwitchButton,
                  state.isLoadingComparison ? styles.disabledButton : null,
                ]}
                accessibilityRole="button"
                accessibilityLabel={t.showAllWeatherButton}
              >
                <Text style={styles.weatherSwitchButtonText}>{t.showAllWeatherButton}</Text>
              </Pressable>
            </View>
          ) : null}

          {/* Alternatives in EXACT server order (zero client-side sorting!) */}
          <View style={styles.cardsSection}>
            {vm.rows.map((row) => (
              <AlternativeCard
                key={`${row.alternative.operator_key}-${row.alternative.line_key}`}
                alternative={row.alternative}
                isHighlightedWinner={row.isHighlightedWinner}
                isTie={row.isTie}
                locale={state.locale}
              />
            ))}
          </View>

          {/* Inline Preference & Weather Toggles */}
          <View style={styles.controlsCard}>
            <Text style={[styles.controlLabel, rtl ? styles.textRtl : styles.textLtr]}>
              {t.preferenceLabel}
            </Text>
            <View style={[styles.chipWrap, rtl ? styles.rowRtl : styles.rowLtr]}>
              {(["reliable", "fastest"] as Preference[]).map((pref) => {
                const active = currentPreference === pref;
                return (
                  <Pressable
                    key={pref}
                    onPress={() => void store.switchPreference(pref)}
                    disabled={state.isLoadingComparison || active}
                    style={[
                      styles.chip,
                      active ? styles.chipActive : null,
                      state.isLoadingComparison ? styles.disabledButton : null,
                    ]}
                    accessibilityRole="button"
                    accessibilityState={{ selected: active, disabled: state.isLoadingComparison }}
                  >
                    <Text style={[styles.chipText, active ? styles.chipTextActive : null]}>
                      {getPreferenceLabel(pref, state.locale)}
                    </Text>
                  </Pressable>
                );
              })}
            </View>

            <Text style={[styles.controlLabelSpacing, rtl ? styles.textRtl : styles.textLtr]}>
              {t.weatherLabel}
            </Text>
            <View style={[styles.chipWrap, rtl ? styles.rowRtl : styles.rowLtr]}>
              {(["all", "dry", "wet"] as WeatherFilter[]).map((wf) => {
                const active = currentWeather === wf;
                return (
                  <Pressable
                    key={wf}
                    onPress={() => void store.switchWeather(wf)}
                    disabled={state.isLoadingComparison || active}
                    style={[
                      styles.chip,
                      active ? styles.chipActive : null,
                      state.isLoadingComparison ? styles.disabledButton : null,
                    ]}
                    accessibilityRole="button"
                    accessibilityState={{ selected: active, disabled: state.isLoadingComparison }}
                  >
                    <Text style={[styles.chipText, active ? styles.chipTextActive : null]}>
                      {getWeatherLabel(wf, state.locale)}
                    </Text>
                  </Pressable>
                );
              })}
            </View>
          </View>

          {/* Navigation Actions — Show Evidence reads directly from context without re-fetching */}
          <View style={styles.footerActions}>
            <Pressable
              onPress={() => router.push("/evidence")}
              style={styles.primaryButton}
              accessibilityRole="button"
            >
              <Text style={styles.primaryButtonText}>{t.showEvidenceButton}</Text>
            </Pressable>

            <Pressable
              onPress={() => router.back()}
              style={styles.secondaryButton}
              accessibilityRole="button"
            >
              <Text style={styles.secondaryButtonText}>
                {result.status === "insufficient_evidence" || result.status === "no_history"
                  ? `${t.changeHourButton} / ${t.changeStopsButton}`
                  : t.editSelectionButton}
              </Text>
            </Pressable>
          </View>
        </>
      ) : null}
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
  emptyState: {
    flex: 1,
    justifyContent: "center",
    padding: 24,
    gap: 16,
  },
  emptyText: {
    fontSize: 16,
    color: "#334155",
  },
  loadingBanner: {
    alignItems: "center",
    gap: 8,
    padding: 10,
    backgroundColor: "#f0fdfa",
    borderRadius: 10,
    borderWidth: 1,
    borderColor: "#99f6e4",
    marginBottom: 12,
  },
  loadingText: {
    fontSize: 13,
    fontWeight: "600",
    color: "#115e59",
  },
  summaryCard: {
    backgroundColor: "#ffffff",
    borderRadius: 12,
    padding: 14,
    borderWidth: 1,
    borderColor: "#e2e8f0",
    marginBottom: 12,
  },
  badgeRow: {
    alignItems: "center",
    gap: 8,
    marginBottom: 6,
    flexWrap: "wrap",
  },
  tagPill: {
    backgroundColor: "#e2e8f0",
    borderRadius: 6,
    paddingHorizontal: 8,
    paddingVertical: 2,
  },
  tagPillText: {
    fontSize: 11,
    fontWeight: "700",
    color: "#334155",
  },
  metaDateText: {
    fontSize: 12,
    color: "#475569",
    flex: 1,
  },
  metaLine: {
    fontSize: 13,
    color: "#475569",
    marginBottom: 4,
  },
  warningBox: {
    backgroundColor: "#fffbeb",
    borderWidth: 1,
    borderColor: "#f59e0b",
    borderRadius: 8,
    padding: 8,
    marginTop: 6,
  },
  warningText: {
    fontSize: 12,
    color: "#92400e",
    fontWeight: "600",
  },
  headlineBox: {
    marginTop: 10,
    paddingTop: 10,
    borderTopWidth: 1,
    borderTopColor: "#f1f5f9",
  },
  headline: {
    fontSize: 20,
    fontWeight: "700",
    color: "#0f172a",
    marginBottom: 6,
  },
  subBody: {
    fontSize: 14,
    color: "#334155",
    marginTop: 3,
  },
  reasonText: {
    fontSize: 13,
    color: "#475569",
    marginTop: 4,
  },
  weatherGapBanner: {
    backgroundColor: "#eff6ff",
    borderWidth: 1,
    borderColor: "#3b82f6",
    borderRadius: 12,
    padding: 12,
    marginBottom: 12,
    gap: 8,
  },
  weatherGapTitle: {
    fontSize: 14,
    fontWeight: "700",
    color: "#1e3a8a",
  },
  weatherGapBody: {
    fontSize: 13,
    color: "#1e40af",
  },
  weatherSwitchButton: {
    backgroundColor: "#1d4ed8",
    borderRadius: 8,
    paddingVertical: 10,
    paddingHorizontal: 14,
    alignItems: "center",
  },
  weatherSwitchButtonText: {
    color: "#ffffff",
    fontSize: 14,
    fontWeight: "700",
  },
  cardsSection: {
    marginBottom: 4,
  },
  controlsCard: {
    backgroundColor: "#ffffff",
    borderRadius: 12,
    padding: 14,
    borderWidth: 1,
    borderColor: "#e2e8f0",
    marginBottom: 14,
  },
  controlLabel: {
    fontSize: 14,
    fontWeight: "700",
    color: "#0f172a",
    marginBottom: 8,
  },
  controlLabelSpacing: {
    fontSize: 14,
    fontWeight: "700",
    color: "#0f172a",
    marginTop: 12,
    marginBottom: 8,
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
    paddingVertical: 8,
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
  footerActions: {
    gap: 10,
  },
  primaryButton: {
    backgroundColor: "#0f766e",
    borderRadius: 10,
    paddingVertical: 14,
    alignItems: "center",
  },
  primaryButtonText: {
    color: "#ffffff",
    fontSize: 15,
    fontWeight: "700",
  },
  secondaryButton: {
    backgroundColor: "#ffffff",
    borderWidth: 1.5,
    borderColor: "#0f766e",
    borderRadius: 10,
    paddingVertical: 12,
    alignItems: "center",
  },
  secondaryButtonText: {
    color: "#0f766e",
    fontSize: 15,
    fontWeight: "700",
  },
  errorCard: {
    backgroundColor: "#fef2f2",
    borderWidth: 1,
    borderColor: "#f87171",
    borderRadius: 12,
    padding: 14,
    marginBottom: 14,
    gap: 8,
  },
  errorTitle: {
    fontSize: 16,
    fontWeight: "700",
    color: "#991b1b",
  },
  errorBody: {
    fontSize: 14,
    color: "#7f1d1d",
  },
  actionRow: {
    gap: 8,
    marginTop: 4,
    flexWrap: "wrap",
  },
  primaryButtonInline: {
    flex: 1,
    minWidth: 120,
    backgroundColor: "#0f766e",
    borderRadius: 8,
    paddingVertical: 10,
    alignItems: "center",
  },
  secondaryButtonInline: {
    flex: 1,
    minWidth: 120,
    backgroundColor: "#ffffff",
    borderWidth: 1,
    borderColor: "#991b1b",
    borderRadius: 8,
    paddingVertical: 10,
    alignItems: "center",
  },
  previousCard: {
    backgroundColor: "#f1f5f9",
    borderWidth: 1,
    borderColor: "#94a3b8",
    borderRadius: 12,
    padding: 12,
    marginBottom: 14,
  },
  previousBannerText: {
    fontSize: 13,
    fontWeight: "700",
    color: "#334155",
    marginBottom: 6,
  },
  previousList: {
    marginTop: 8,
  },
  disabledButton: {
    opacity: 0.45,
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
