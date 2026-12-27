import React from "react";
import { Pressable, StyleSheet, Text } from "react-native";
import { Stack } from "expo-router";
import { ComparisonProvider, useComparison } from "../src/context/ComparisonContext";
import { getStrings } from "../src/i18n/strings";

function LanguageToggleButton() {
  const { state, store } = useComparison();
  const t = getStrings(state.locale);

  return (
    <Pressable
      onPress={() => store.toggleLocale()}
      style={styles.langButton}
      accessibilityRole="button"
      accessibilityLabel={state.locale === "he" ? "Switch language to English" : "החלף שפה לעברית"}
    >
      <Text style={styles.langButtonText}>{t.toggleLangLabel}</Text>
    </Pressable>
  );
}

function AppStack() {
  const { state } = useComparison();
  const t = getStrings(state.locale);

  return (
    <Stack
      screenOptions={{
        headerStyle: { backgroundColor: "#0f766e" },
        headerTintColor: "#ffffff",
        headerTitleStyle: { fontWeight: "700" },
        headerRight: () => <LanguageToggleButton />,
        contentStyle: { backgroundColor: "#f8fafc" },
      }}
    >
      <Stack.Screen name="index" options={{ title: t.screenCompare }} />
      <Stack.Screen name="results" options={{ title: t.screenResults }} />
      <Stack.Screen name="evidence" options={{ title: t.screenEvidence }} />
    </Stack>
  );
}

export default function RootLayout() {
  return (
    <ComparisonProvider initialLocale="he">
      <AppStack />
    </ComparisonProvider>
  );
}

const styles = StyleSheet.create({
  langButton: {
    paddingHorizontal: 10,
    paddingVertical: 5,
    borderRadius: 8,
    backgroundColor: "rgba(255,255,255,0.2)",
  },
  langButtonText: {
    color: "#ffffff",
    fontWeight: "700",
    fontSize: 13,
  },
});
