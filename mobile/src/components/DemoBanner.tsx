import React from "react";
import { StyleSheet, Text, View } from "react-native";
import { getStrings, isRTL, type Locale } from "../i18n/strings";

export interface DemoBannerProps {
  visible: boolean;
  fixture?: string | null;
  locale: Locale;
}

/**
 * Visible on every screen displaying synthetic or replayed demo data.
 * Uses text + badge border (not color alone) and explicit accessibility metadata.
 */
export function DemoBanner({ visible, fixture, locale }: DemoBannerProps) {
  if (!visible) {
    return null;
  }

  const t = getStrings(locale);
  const rtl = isRTL(locale);
  const fixtureTag = fixture ? ` (${fixture})` : "";
  const label = `${t.demoBadge}${fixtureTag}`;

  return (
    <View
      style={[styles.banner, rtl ? styles.rowRtl : styles.rowLtr]}
      accessible
      accessibilityRole="text"
      accessibilityLabel={label}
    >
      <View style={styles.pill}>
        <Text style={styles.pillText}>DEMO</Text>
      </View>
      <Text style={[styles.text, rtl ? styles.textRtl : styles.textLtr]}>{label}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  banner: {
    backgroundColor: "#fef3c7",
    borderColor: "#d97706",
    borderWidth: 1,
    borderRadius: 10,
    paddingHorizontal: 12,
    paddingVertical: 8,
    alignItems: "center",
    gap: 8,
    marginBottom: 12,
  },
  rowLtr: {
    flexDirection: "row",
  },
  rowRtl: {
    flexDirection: "row-reverse",
  },
  pill: {
    backgroundColor: "#b45309",
    borderRadius: 6,
    paddingHorizontal: 6,
    paddingVertical: 2,
  },
  pillText: {
    color: "#ffffff",
    fontSize: 11,
    fontWeight: "700",
    letterSpacing: 0.5,
  },
  text: {
    flex: 1,
    color: "#78350f",
    fontSize: 13,
    fontWeight: "600",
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
