import React, { useEffect, useRef, useState } from "react";
import {
  ActivityIndicator,
  Pressable,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import {
  getStrings,
  isRTL,
  translateValidationError,
  type Locale,
} from "../i18n/strings";
import { ApiClientError, searchStops } from "../lib/api";
import type { StopItem } from "../types/comparison";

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

function formatStopQuery(stop: StopItem | null): string {
  return stop ? `${stop.name} · ${stop.stop_key}` : "";
}

export interface StopSearchInputProps {
  label: string;
  placeholder: string;
  selectedStop: StopItem | null;
  /** Optional origin stop_key to restrict results to downstream stops via GET /v1/stops. */
  originStopKey?: number | null;
  disabled?: boolean;
  fieldErrorCode?: string | null;
  locale: Locale;
  /** Incremented by parent when stops are externally swapped or reset. */
  syncToken?: number;
  onSelectStop: (stop: StopItem) => void;
  onClearStop: () => void;
}

/**
 * Reusable debounced stop autocomplete input backed by `GET /v1/stops`.
 * Handles cancellation, pagination ("Load more"), and RTL/LTR presentation without
 * implementing any transit filtering or ranking logic in React.
 */
export function StopSearchInput({
  label,
  placeholder,
  selectedStop,
  originStopKey,
  disabled = false,
  fieldErrorCode,
  locale,
  syncToken = 0,
  onSelectStop,
  onClearStop,
}: StopSearchInputProps) {
  const t = getStrings(locale);
  const rtl = isRTL(locale);

  const [search, setSearch] = useState<StopSearchState>(() => ({
    ...EMPTY_SEARCH,
    query: formatStopQuery(selectedStop),
  }));

  const abortRef = useRef<AbortController | null>(null);
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const cancelPending = () => {
    if (timerRef.current) {
      clearTimeout(timerRef.current);
      timerRef.current = null;
    }
    abortRef.current?.abort();
    abortRef.current = null;
  };

  useEffect(() => () => cancelPending(), []);

  // Reset when disabled or when the upstream origin changes (downstream-only list).
  useEffect(() => {
    if (disabled) {
      cancelPending();
      setSearch(EMPTY_SEARCH);
    }
  }, [disabled]);

  const prevOriginKeyRef = useRef<number | null | undefined>(originStopKey);
  useEffect(() => {
    if (prevOriginKeyRef.current !== originStopKey) {
      prevOriginKeyRef.current = originStopKey;
      cancelPending();
      setSearch({
        ...EMPTY_SEARCH,
        query: formatStopQuery(selectedStop),
      });
    }
  }, [originStopKey, selectedStop]);

  // Sync displayed text when the parent swaps stops externally.
  const prevSyncTokenRef = useRef<number>(syncToken);
  useEffect(() => {
    if (prevSyncTokenRef.current !== syncToken) {
      prevSyncTokenRef.current = syncToken;
      cancelPending();
      setSearch({
        ...EMPTY_SEARCH,
        query: formatStopQuery(selectedStop),
      });
    }
  }, [syncToken, selectedStop]);

  const runStopSearch = async (q: string, offset: number, append: boolean) => {
    const trimmed = q.trim();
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

    if (disabled) {
      return;
    }

    const controller = new AbortController();
    abortRef.current = controller;

    setSearch((prev) => ({ ...prev, loading: true, error: null }));

    try {
      const response = await searchStops(
        {
          q: trimmed,
          origin: originStopKey ?? undefined,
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

  const handleQueryChange = (text: string) => {
    cancelPending();
    if (selectedStop) {
      onClearStop();
    }
    setSearch({ ...EMPTY_SEARCH, query: text });
    timerRef.current = setTimeout(() => {
      void runStopSearch(text, 0, false);
    }, STOP_DEBOUNCE_MS);
  };

  const handleSelect = (stop: StopItem) => {
    cancelPending();
    onSelectStop(stop);
    setSearch({
      query: formatStopQuery(stop),
      items: [],
      nextOffset: null,
      loading: false,
      error: null,
      hasSearched: false,
    });
  };

  return (
    <View style={styles.section}>
      <Text style={[styles.sectionLabel, rtl ? styles.textRtl : styles.textLtr]}>
        {label}
      </Text>
      <TextInput
        value={search.query}
        onChangeText={handleQueryChange}
        editable={!disabled}
        placeholder={placeholder}
        placeholderTextColor="#94a3b8"
        style={[
          styles.input,
          disabled ? styles.inputDisabled : null,
          rtl ? styles.textRtl : styles.textLtr,
          fieldErrorCode ? styles.inputError : null,
        ]}
        accessibilityLabel={label}
      />
      {fieldErrorCode ? (
        <Text style={[styles.errorText, rtl ? styles.textRtl : styles.textLtr]}>
          {translateValidationError(fieldErrorCode, "", locale)}
        </Text>
      ) : null}

      {selectedStop ? (
        <Text style={[styles.selectedStopChip, rtl ? styles.textRtl : styles.textLtr]}>
          {`${selectedStop.name}${selectedStop.city ? ` · ${selectedStop.city}` : ""} · ${selectedStop.stop_key}`}
        </Text>
      ) : null}

      {search.loading ? (
        <View style={[styles.inlineLoading, rtl ? styles.rowRtl : styles.rowLtr]}>
          <ActivityIndicator size="small" color="#0f766e" />
          <Text style={styles.mutedText}>{t.searchingStops}</Text>
        </View>
      ) : null}

      {search.error ? (
        <Text style={[styles.errorText, rtl ? styles.textRtl : styles.textLtr]}>
          {search.error}
        </Text>
      ) : null}

      {search.items.length > 0 ? (
        <View style={styles.resultsList}>
          {search.items.map((stop) => (
            <Pressable
              key={stop.stop_key}
              onPress={() => handleSelect(stop)}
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
          {search.nextOffset !== null ? (
            <Pressable
              onPress={() => void runStopSearch(search.query, search.nextOffset ?? 0, true)}
              style={styles.loadMoreButton}
              accessibilityRole="button"
            >
              <Text style={styles.loadMoreText}>{t.loadMoreStops}</Text>
            </Pressable>
          ) : null}
        </View>
      ) : search.hasSearched && !search.loading && !search.error ? (
        <Text style={[styles.mutedText, rtl ? styles.textRtl : styles.textLtr]}>
          {t.noStopsFound}
        </Text>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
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
  errorText: {
    fontSize: 13,
    color: "#991b1b",
    marginTop: 4,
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
