import React from "react";
import { StyleSheet, Text, View } from "react-native";
import {
  formatDurationLimit,
  formatScore,
  getLineLabel,
  getStrings,
  isRTL,
  type Locale,
} from "../i18n/strings";
import type { AlternativeResult } from "../types/comparison";

export interface AlternativeCardProps {
  alternative: AlternativeResult;
  isHighlightedWinner: boolean;
  isTie: boolean;
  locale: Locale;
}

/**
 * Stacked narrow-phone friendly card for one transit alternative.
 * Renders server-provided values verbatim (never sorts, never divides, never coerces null to 0).
 */
export function AlternativeCard({
  alternative,
  isHighlightedWinner,
  isTie,
  locale,
}: AlternativeCardProps) {
  const t = getStrings(locale);
  const rtl = isRTL(locale);
  const lineLabel = getLineLabel(alternative);
  const scoreText = formatScore(alternative.score, locale);
  const p50Text = formatDurationLimit(alternative.p50_min, locale);
  const p90Text = formatDurationLimit(alternative.p90_min, locale);

  const statusTag = isHighlightedWinner
    ? t.recommendedBadge
    : isTie
      ? t.tieBadge
      : null;

  const showSampleCountsRow =
    alternative.score === null && alternative.p50_min === null && alternative.p90_min === null;

  const accessibilitySummary = [
    `${t.linePrefix} ${lineLabel}`,
    alternative.operator_name,
    statusTag,
    `${t.scoreLabel}: ${scoreText}`,
    `${t.typicalLabel}: ${p50Text}`,
    `${t.p90Label}: ${p90Text}`,
  ]
    .filter(Boolean)
    .join(", ");

  return (
    <View
      style={[
        styles.card,
        isHighlightedWinner ? styles.winnerCard : styles.neutralCard,
      ]}
      accessible
      accessibilityRole="summary"
      accessibilityLabel={accessibilitySummary}
    >
      <View style={[styles.headerRow, rtl ? styles.rowRtl : styles.rowLtr]}>
        <View style={styles.identityBlock}>
          <Text style={[styles.lineTitle, rtl ? styles.textRtl : styles.textLtr]}>
            {`${t.linePrefix} ${lineLabel}`}
          </Text>
          {alternative.operator_name ? (
            <Text style={[styles.metaText, rtl ? styles.textRtl : styles.textLtr]}>
              {alternative.operator_name}
              {alternative.route_direction
                ? ` · ${t.directionPrefix} ${alternative.route_direction}`
                : ""}
            </Text>
          ) : null}
          {alternative.route_name ? (
            <Text style={[styles.routeText, rtl ? styles.textRtl : styles.textLtr]}>
              {alternative.route_name}
            </Text>
          ) : null}
        </View>

        {statusTag ? (
          <View style={[styles.badge, isHighlightedWinner ? styles.winnerBadge : styles.tieBadge]}>
            <Text
              style={[
                styles.badgeText,
                isHighlightedWinner ? styles.winnerBadgeText : styles.tieBadgeText,
              ]}
            >
              {statusTag}
            </Text>
          </View>
        ) : null}
      </View>

      <View style={[styles.metricsGrid, rtl ? styles.rowRtl : styles.rowLtr]}>
        <View style={styles.metricCell}>
          <Text style={[styles.metricLabel, rtl ? styles.textRtl : styles.textLtr]}>
            {t.scoreLabel}
          </Text>
          <Text
            style={[
              styles.metricValue,
              alternative.score === null ? styles.suppressedValue : null,
              rtl ? styles.textRtl : styles.textLtr,
            ]}
          >
            {scoreText}
          </Text>
        </View>

        <View style={styles.metricCell}>
          <Text style={[styles.metricLabel, rtl ? styles.textRtl : styles.textLtr]}>
            {t.typicalLabel}
          </Text>
          <Text style={[styles.metricValue, rtl ? styles.textRtl : styles.textLtr]}>
            {p50Text}
          </Text>
        </View>

        <View style={styles.metricCell}>
          <Text style={[styles.metricLabel, rtl ? styles.textRtl : styles.textLtr]}>
            {t.p90Label}
          </Text>
          <Text style={[styles.metricValue, rtl ? styles.textRtl : styles.textLtr]}>
            {p90Text}
          </Text>
        </View>
      </View>

      {showSampleCountsRow ? (
        <View style={[styles.countsRow, rtl ? styles.rowRtl : styles.rowLtr]}>
          <View style={styles.countCell}>
            <Text style={[styles.countLabel, rtl ? styles.textRtl : styles.textLtr]}>
              {t.scheduledCountLabel}
            </Text>
            <Text style={[styles.countValue, rtl ? styles.textRtl : styles.textLtr]}>
              {alternative.raw_planned}
            </Text>
          </View>
          <View style={styles.countCell}>
            <Text style={[styles.countLabel, rtl ? styles.textRtl : styles.textLtr]}>
              {t.retainedCountLabel}
            </Text>
            <Text style={[styles.countValue, rtl ? styles.textRtl : styles.textLtr]}>
              {alternative.planned ?? 0}
            </Text>
          </View>
          <View style={styles.countCell}>
            <Text style={[styles.countLabel, rtl ? styles.textRtl : styles.textLtr]}>
              {t.timedSegmentsLabel}
            </Text>
            <Text style={[styles.countValue, rtl ? styles.textRtl : styles.textLtr]}>
              {alternative.valid_pairs ?? 0}
            </Text>
          </View>
        </View>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  card: {
    borderRadius: 12,
    padding: 14,
    marginBottom: 12,
    borderWidth: 1.5,
  },
  winnerCard: {
    backgroundColor: "#f0fdfa",
    borderColor: "#0f766e",
  },
  neutralCard: {
    backgroundColor: "#ffffff",
    borderColor: "#cbd5e1",
  },
  headerRow: {
    justifyContent: "space-between",
    alignItems: "flex-start",
    gap: 8,
    marginBottom: 10,
  },
  identityBlock: {
    flex: 1,
  },
  lineTitle: {
    fontSize: 18,
    fontWeight: "700",
    color: "#0f172a",
  },
  metaText: {
    fontSize: 13,
    color: "#475569",
    marginTop: 2,
  },
  routeText: {
    fontSize: 12,
    color: "#64748b",
    marginTop: 2,
  },
  badge: {
    borderRadius: 999,
    paddingHorizontal: 10,
    paddingVertical: 4,
  },
  winnerBadge: {
    backgroundColor: "#0f766e",
  },
  tieBadge: {
    backgroundColor: "#e2e8f0",
  },
  badgeText: {
    fontSize: 12,
    fontWeight: "700",
  },
  winnerBadgeText: {
    color: "#ffffff",
  },
  tieBadgeText: {
    color: "#334155",
  },
  metricsGrid: {
    flexWrap: "wrap",
    gap: 10,
    borderTopWidth: 1,
    borderTopColor: "#e2e8f0",
    paddingTop: 10,
  },
  metricCell: {
    minWidth: 92,
    flex: 1,
  },
  metricLabel: {
    fontSize: 12,
    color: "#475569",
    marginBottom: 2,
  },
  metricValue: {
    fontSize: 16,
    fontWeight: "700",
    color: "#0f172a",
  },
  suppressedValue: {
    fontSize: 13,
    fontWeight: "600",
    color: "#64748b",
  },
  countsRow: {
    flexWrap: "wrap",
    gap: 10,
    borderTopWidth: 1,
    borderTopColor: "#e2e8f0",
    marginTop: 10,
    paddingTop: 10,
  },
  countCell: {
    minWidth: 84,
    flex: 1,
  },
  countLabel: {
    fontSize: 11,
    color: "#64748b",
  },
  countValue: {
    fontSize: 15,
    fontWeight: "600",
    color: "#1e293b",
    marginTop: 2,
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
