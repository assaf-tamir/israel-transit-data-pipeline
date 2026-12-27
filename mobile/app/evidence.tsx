import React from "react";
import { Linking, Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { useRouter } from "expo-router";
import { DemoBanner } from "../src/components/DemoBanner";
import { useComparison } from "../src/context/ComparisonContext";
import {
  explainDurations,
  formatDurationLimit,
  formatMinutes,
  formatPercent,
  formatScore,
  formatWeatherAttribution,
  getLineLabel,
  getStrings,
  getWeatherStatusLabel,
  isRTL,
  translateReasonCode,
  translateWarningCode,
} from "../src/i18n/strings";
import type { AlternativeResult } from "../src/types/comparison";

/**
 * Evidence screen: reads the active comparison result (or single-option candidate)
 * directly from ComparisonContext with ZERO additional network calls.
 */
export default function EvidenceScreen() {
  const router = useRouter();
  const { state } = useComparison();
  const t = getStrings(state.locale);
  const rtl = isRTL(state.locale);

  const result = state.result;
  const singleCandidate = !result ? state.singleOptionCandidate : null;

  const alternatives: AlternativeResult[] = result
    ? result.alternatives
    : singleCandidate?.evidence
      ? [singleCandidate.evidence]
      : [];

  if (!result && !singleCandidate) {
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

  const explanations = alternatives
    .map((alt) => explainDurations(alt, state.locale))
    .filter(Boolean);

  const weatherBreakdown = result?.weather_breakdown ?? null;

  return (
    <ScrollView style={styles.screen} contentContainerStyle={styles.content}>
      <DemoBanner
        visible={result?.source === "demo"}
        fixture={result?.fixture}
        locale={state.locale}
      />

      {/* Per-line Sample Counts */}
      <View style={styles.card}>
        <Text style={[styles.sectionTitle, rtl ? styles.textRtl : styles.textLtr]}>
          {t.evidenceCountsTitle}
        </Text>

        {alternatives.map((alt) => {
          const lineLabel = getLineLabel(alt);
          return (
            <View
              key={`${alt.operator_key}-${alt.line_key}`}
              style={styles.lineEvidenceBlock}
            >
              <Text style={[styles.lineHeader, rtl ? styles.textRtl : styles.textLtr]}>
                {`${t.linePrefix} ${lineLabel}${alt.operator_name ? ` · ${alt.operator_name}` : ""}`}
              </Text>
              <Text style={[styles.metricRowText, rtl ? styles.textRtl : styles.textLtr]}>
                {`${t.scoreLabel}: ${formatScore(alt.score, state.locale)}`}
              </Text>
              <Text style={[styles.metricRowText, rtl ? styles.textRtl : styles.textLtr]}>
                {`${t.matchedOfPlanned}: \u2066${alt.matched ?? 0} / ${alt.planned ?? 0}\u2069 (${t.scheduledCountLabel}: ${alt.raw_planned})`}
              </Text>
              <Text style={[styles.metricRowText, rtl ? styles.textRtl : styles.textLtr]}>
                {`${t.onTimeOfValidDest}: \u2066${alt.on_time ?? 0} / ${alt.valid_destination ?? 0}\u2069`}
              </Text>
              <Text style={[styles.metricRowText, rtl ? styles.textRtl : styles.textLtr]}>
                {`${t.destinationCoverageLabel}: ${formatPercent(alt.destination_coverage_pct)}`}
              </Text>
              <Text style={[styles.metricRowText, rtl ? styles.textRtl : styles.textLtr]}>
                {`${t.validPairsLabel}: ${alt.valid_pairs ?? 0} (${t.pairCoverageLabel}: ${formatPercent(alt.pair_coverage_pct)})`}
              </Text>
              <Text style={[styles.metricRowText, rtl ? styles.textRtl : styles.textLtr]}>
                {`${t.availableDatesLabel}: \u2066${alt.available_dates_count ?? 0} / ${alt.shared_dates_count ?? 0}\u2069`}
              </Text>

              {alt.suppression_reasons && alt.suppression_reasons.length > 0 ? (
                <View style={styles.reasonList}>
                  {alt.suppression_reasons.map((code) => (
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
          );
        })}
      </View>

      {explanations.length > 0 ? (
        <View style={styles.card}>
          <Text style={[styles.sectionTitle, rtl ? styles.textRtl : styles.textLtr]}>
            {t.durationExplanationTitle}
          </Text>
          {explanations.map((sentence, idx) => (
            <Text
              key={`duration-${idx}`}
              style={[styles.bodyText, rtl ? styles.textRtl : styles.textLtr]}
            >
              {sentence}
            </Text>
          ))}
        </View>
      ) : null}

      {/* Score Disclaimer */}
      <View style={styles.card}>
        <Text style={[styles.sectionTitle, rtl ? styles.textRtl : styles.textLtr]}>
          {t.scoreDisclaimerTitle}
        </Text>
        <Text style={[styles.bodyText, rtl ? styles.textRtl : styles.textLtr]}>
          {t.scoreDisclaimerBody}
        </Text>
      </View>

      {/* Shared Dates & Excluded Dates */}
      {result ? (
        <View style={styles.card}>
          <Text style={[styles.sectionTitle, rtl ? styles.textRtl : styles.textLtr]}>
            {`${t.sharedDatesTitle} (${result.shared_dates.length})`}
          </Text>
          <Text style={[styles.bodyText, rtl ? styles.textRtl : styles.textLtr]}>
            {result.shared_dates.length > 0 ? result.shared_dates.join(", ") : "—"}
          </Text>

          <Text style={[styles.subTitle, rtl ? styles.textRtl : styles.textLtr]}>
            {`${t.excludedDatesTitle} (${result.excluded_dates.length})`}
          </Text>
          {result.excluded_dates.length === 0 ? (
            <Text style={[styles.mutedText, rtl ? styles.textRtl : styles.textLtr]}>
              {t.noExcludedDates}
            </Text>
          ) : (
            result.excluded_dates.map((item) => (
              <View key={item.date} style={styles.excludedRow}>
                <Text style={[styles.excludedDate, rtl ? styles.textRtl : styles.textLtr]}>
                  {item.date}
                </Text>
                <Text style={[styles.mutedText, rtl ? styles.textRtl : styles.textLtr]}>
                  {item.reasons.map((r) => translateReasonCode(r, state.locale)).join(" · ")}
                </Text>
              </View>
            ))
          )}
        </View>
      ) : null}

      {/* Weather Breakdown & Open-Meteo CC BY 4.0 Attribution */}
      {result ? (
        <View style={styles.card}>
          <Text style={[styles.sectionTitle, rtl ? styles.textRtl : styles.textLtr]}>
            {t.weatherBreakdownTitle}
          </Text>

          {weatherBreakdown ? (
            <>
              <Text style={[styles.metricRowText, rtl ? styles.textRtl : styles.textLtr]}>
                {`${t.weatherLabel}: ${getWeatherStatusLabel(weatherBreakdown.weather_status, state.locale)}`}
              </Text>
              <Text style={[styles.metricRowText, rtl ? styles.textRtl : styles.textLtr]}>
                {`${t.weatherMatchedRidesLabel}: \u2066${weatherBreakdown.matched_rides} / ${weatherBreakdown.total_rides}\u2069 (${formatPercent(weatherBreakdown.weather_match_rate_pct)})`}
              </Text>

              {weatherBreakdown.by_line.map((row) => (
                <View key={`weather-${row.line_key}`} style={styles.weatherLineRow}>
                  <Text style={[styles.lineHeader, rtl ? styles.textRtl : styles.textLtr]}>
                    {`${t.linePrefix} ${row.line_number || row.line_key}`}
                  </Text>
                  <Text style={[styles.metricRowText, rtl ? styles.textRtl : styles.textLtr]}>
                    {`${t.weatherDryLabel}: ${formatDurationLimit(row.dry_p90_min, state.locale)} (\u2066${row.dry_pairs} / ${row.dry_dates}\u2069)`}
                  </Text>
                  <Text style={[styles.metricRowText, rtl ? styles.textRtl : styles.textLtr]}>
                    {`${t.weatherWetLabel}: ${formatDurationLimit(row.wet_p90_min, state.locale)} (\u2066${row.wet_pairs} / ${row.wet_dates}\u2069)`}
                  </Text>
                  <Text style={[styles.metricRowText, rtl ? styles.textRtl : styles.textLtr]}>
                    {`${t.weatherDiffLabel}: ${formatMinutes(row.p90_diff_min, state.locale)}`}
                  </Text>
                </View>
              ))}
            </>
          ) : (
            <Text style={[styles.mutedText, rtl ? styles.textRtl : styles.textLtr]}>
              {translateReasonCode("weather_unavailable", state.locale)}
            </Text>
          )}

          <Text style={[styles.disclaimerText, rtl ? styles.textRtl : styles.textLtr]}>
            {t.weatherAssociationNote}
          </Text>
          <Text style={[styles.attributionText, rtl ? styles.textRtl : styles.textLtr]}>
            {formatWeatherAttribution(result.weather_attribution, state.locale)}
          </Text>
          <Text style={[styles.attributionText, rtl ? styles.textRtl : styles.textLtr]}>
            <Text accessibilityRole="link" onPress={() => void Linking.openURL(result.weather_attribution.url)}>
              {result.weather_attribution.provider}
            </Text>
            {" · "}
            <Text accessibilityRole="link" onPress={() => void Linking.openURL(result.weather_attribution.license_url)}>
              {result.weather_attribution.license}
            </Text>
          </Text>
        </View>
      ) : null}

      {/* Freshness & Warnings */}
      {result ? (
        <View style={styles.card}>
          <Text style={[styles.sectionTitle, rtl ? styles.textRtl : styles.textLtr]}>
            {t.freshnessTitle}
          </Text>
          <Text style={[styles.metricRowText, rtl ? styles.textRtl : styles.textLtr]}>
            {`${t.latestServiceDateLabel}: ${result.freshness.latest_service_date ?? "—"}`}
          </Text>
          <Text style={[styles.metricRowText, rtl ? styles.textRtl : styles.textLtr]}>
            {`${t.asOfDateLabel}: ${result.freshness.as_of_date}`}
          </Text>
          {result.warnings.map((code) => (
            <View key={code} style={styles.warningBox}>
              <Text style={[styles.warningText, rtl ? styles.textRtl : styles.textLtr]}>
                {translateWarningCode(code, state.locale)}
              </Text>
            </View>
          ))}
        </View>
      ) : null}

      <Pressable
        onPress={() => router.back()}
        style={styles.secondaryButton}
        accessibilityRole="button"
      >
        <Text style={styles.secondaryButtonText}>{t.backToResultsButton}</Text>
      </Pressable>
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
  card: {
    backgroundColor: "#ffffff",
    borderRadius: 12,
    padding: 14,
    marginBottom: 14,
    borderWidth: 1,
    borderColor: "#e2e8f0",
  },
  sectionTitle: {
    fontSize: 16,
    fontWeight: "700",
    color: "#0f172a",
    marginBottom: 8,
  },
  subTitle: {
    fontSize: 14,
    fontWeight: "700",
    color: "#334155",
    marginTop: 12,
    marginBottom: 6,
  },
  lineEvidenceBlock: {
    borderTopWidth: 1,
    borderTopColor: "#f1f5f9",
    paddingTop: 10,
    marginTop: 8,
    gap: 4,
  },
  lineHeader: {
    fontSize: 15,
    fontWeight: "700",
    color: "#0f766e",
    marginBottom: 2,
  },
  metricRowText: {
    fontSize: 13,
    color: "#1e293b",
  },
  bodyText: {
    fontSize: 14,
    color: "#334155",
    lineHeight: 20,
    marginBottom: 6,
  },
  mutedText: {
    fontSize: 13,
    color: "#64748b",
  },
  reasonList: {
    marginTop: 4,
  },
  reasonText: {
    fontSize: 12,
    color: "#b45309",
    marginTop: 2,
  },
  excludedRow: {
    paddingVertical: 6,
    borderBottomWidth: 1,
    borderBottomColor: "#f1f5f9",
  },
  excludedDate: {
    fontSize: 13,
    fontWeight: "600",
    color: "#0f172a",
  },
  weatherLineRow: {
    borderTopWidth: 1,
    borderTopColor: "#f1f5f9",
    paddingTop: 8,
    marginTop: 8,
    gap: 2,
  },
  disclaimerText: {
    fontSize: 12,
    color: "#475569",
    marginTop: 10,
  },
  attributionText: {
    fontSize: 12,
    fontWeight: "600",
    color: "#0f766e",
    marginTop: 6,
  },
  warningBox: {
    backgroundColor: "#fffbeb",
    borderWidth: 1,
    borderColor: "#f59e0b",
    borderRadius: 8,
    padding: 8,
    marginTop: 8,
  },
  warningText: {
    fontSize: 12,
    color: "#92400e",
    fontWeight: "600",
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
  textLtr: {
    textAlign: "left",
    writingDirection: "ltr",
  },
  textRtl: {
    textAlign: "right",
    writingDirection: "rtl",
  },
});
