import type {
  ApiErrorPayload,
  CandidateRequestPayload,
  CandidatesResponse,
  ComparisonRequestPayload,
  ComparisonResponse,
  DemoFixtureName,
  HealthResponse,
  Preference,
  StopSearchResponse,
  WeatherFilter,
} from "../types/comparison";

export const DEFAULT_API_TIMEOUT_MS = 10_000;
const DEFAULT_LOCAL_API_URL = "http://127.0.0.1:8000";

export type ApiErrorKind =
  | "validation"
  | "demo_disabled"
  | "unavailable"
  | "network"
  | "timeout"
  | "aborted"
  | "http";

export class ApiClientError extends Error {
  readonly kind: ApiErrorKind;
  readonly status: number | null;
  readonly code: string;
  readonly field: string | null;
  readonly detail: string;

  constructor(params: {
    kind: ApiErrorKind;
    status: number | null;
    code: string;
    field?: string | null;
    detail: string;
  }) {
    super(params.detail);
    this.name = "ApiClientError";
    this.kind = params.kind;
    this.status = params.status;
    this.code = params.code;
    this.field = params.field ?? null;
    this.detail = params.detail;
  }
}

export interface ApiRequestOptions {
  baseUrl?: string;
  timeoutMs?: number;
  signal?: AbortSignal;
  fetchImpl?: typeof fetch;
}

/**
 * Normalize an API origin URL by stripping trailing slashes and any trailing `/v1`.
 */
export function normalizeApiBaseUrl(rawUrl?: string | null): string {
  const trimmed = (rawUrl ?? "").trim();
  if (!trimmed) {
    return DEFAULT_LOCAL_API_URL;
  }
  const withoutSlash = trimmed.replace(/\/+$/, "");
  const withoutV1 = withoutSlash.replace(/\/v1$/i, "");
  return withoutV1.replace(/\/+$/, "") || DEFAULT_LOCAL_API_URL;
}

/**
 * Read public API base URL using Expo's required static expression.
 * Zero secrets or private provider URLs are ever read here.
 */
export function getApiBaseUrl(): string {
  return normalizeApiBaseUrl(process.env.EXPO_PUBLIC_API_URL);
}

export function buildApiUrl(
  path: string,
  query?: Record<string, string | number | null | undefined>,
  baseUrl?: string
): string {
  const origin = normalizeApiBaseUrl(baseUrl ?? getApiBaseUrl());
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  const url = new URL(`${origin}${normalizedPath}`);
  if (query) {
    for (const [key, value] of Object.entries(query)) {
      if (value !== undefined && value !== null && value !== "") {
        url.searchParams.set(key, String(value));
      }
    }
  }
  return url.toString();
}

function extractErrorFields(payload: ApiErrorPayload | null): {
  code: string;
  field: string | null;
  detail: string;
} {
  if (!payload || typeof payload !== "object") {
    return { code: "http_error", field: null, detail: "" };
  }

  // Standard FastAPI ValidationError handler from api/main.py: { code, field, detail }
  if (typeof payload.code === "string") {
    return {
      code: payload.code,
      field: typeof payload.field === "string" ? payload.field : null,
      detail: typeof payload.detail === "string" ? payload.detail : payload.code,
    };
  }

  // Fallback for default FastAPI/Pydantic 422 payload: { detail: [{ loc, msg, type }] }
  if (Array.isArray(payload.detail) && payload.detail.length > 0) {
    const first = payload.detail[0] as { loc?: unknown[]; msg?: unknown; type?: unknown };
    const loc = Array.isArray(first?.loc) ? first.loc : [];
    const lastLoc = loc.length > 0 ? String(loc[loc.length - 1]) : null;
    const msg = typeof first?.msg === "string" ? first.msg : "Invalid input";
    const typeCode = typeof first?.type === "string" ? first.type : "validation_error";
    return {
      code: typeCode,
      field: lastLoc,
      detail: msg,
    };
  }

  if (typeof payload.detail === "string") {
    return { code: "http_error", field: null, detail: payload.detail };
  }

  return { code: "http_error", field: null, detail: "" };
}

function isAbortError(err: unknown): boolean {
  return (
    typeof err === "object" &&
    err !== null &&
    "name" in err &&
    (err as { name?: unknown }).name === "AbortError"
  );
}

async function requestJson<T>(
  path: string,
  init: {
    method: "GET" | "POST";
    query?: Record<string, string | number | null | undefined>;
    body?: unknown;
    isDemoEndpoint?: boolean;
  },
  options?: ApiRequestOptions
): Promise<T> {
  const fetchFn = options?.fetchImpl ?? globalThis.fetch;
  if (typeof fetchFn !== "function") {
    throw new ApiClientError({
      kind: "network",
      status: null,
      code: "fetch_unavailable",
      detail: "Fetch API is unavailable in this environment.",
    });
  }

  const timeoutMs = options?.timeoutMs ?? DEFAULT_API_TIMEOUT_MS;
  const controller = new AbortController();
  let timedOut = false;
  let abortedByCaller = false;

  const onCallerAbort = () => {
    abortedByCaller = true;
    controller.abort();
  };

  if (options?.signal) {
    if (options.signal.aborted) {
      abortedByCaller = true;
      controller.abort();
    } else {
      options.signal.addEventListener("abort", onCallerAbort, { once: true });
    }
  }

  const timeoutId = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);

  const url = buildApiUrl(path, init.query, options?.baseUrl);
  const headers: Record<string, string> = {
    Accept: "application/json",
  };
  let serializedBody: string | undefined;
  if (init.body !== undefined) {
    headers["Content-Type"] = "application/json";
    serializedBody = JSON.stringify(init.body);
  }

  try {
    const response = await fetchFn(url, {
      method: init.method,
      headers,
      body: serializedBody,
      signal: controller.signal,
    });

    if (response.ok) {
      return (await response.json()) as T;
    }

    let payload: ApiErrorPayload | null = null;
    try {
      payload = (await response.json()) as ApiErrorPayload;
    } catch {
      payload = null;
    }

    const parsed = extractErrorFields(payload);

    if (response.status === 422) {
      throw new ApiClientError({
        kind: "validation",
        status: 422,
        code: parsed.code === "http_error" ? "validation_error" : parsed.code,
        field: parsed.field,
        detail: parsed.detail || "Invalid request input.",
      });
    }

    if (response.status === 404 && init.isDemoEndpoint) {
      throw new ApiClientError({
        kind: "demo_disabled",
        status: 404,
        code: parsed.code === "http_error" ? "demo_disabled" : parsed.code,
        field: null,
        detail: parsed.detail || "Demo examples are disabled on this server.",
      });
    }

    if (response.status === 503) {
      throw new ApiClientError({
        kind: "unavailable",
        status: 503,
        code: parsed.code === "http_error" ? "temporarily_unavailable" : parsed.code,
        field: null,
        detail: parsed.detail || "Transit comparison data is temporarily unavailable.",
      });
    }

    throw new ApiClientError({
      kind: "http",
      status: response.status,
      code: parsed.code,
      field: parsed.field,
      detail: parsed.detail || `Request failed with HTTP ${response.status}.`,
    });
  } catch (err) {
    if (err instanceof ApiClientError) {
      throw err;
    }
    if (abortedByCaller) {
      throw new ApiClientError({
        kind: "aborted",
        status: null,
        code: "request_aborted",
        detail: "Request was cancelled.",
      });
    }
    if (timedOut || isAbortError(err)) {
      throw new ApiClientError({
        kind: "timeout",
        status: null,
        code: "request_timeout",
        detail: "Request timed out.",
      });
    }
    throw new ApiClientError({
      kind: "network",
      status: null,
      code: "network_error",
      detail: err instanceof Error ? err.message : "Network request failed.",
    });
  } finally {
    clearTimeout(timeoutId);
    if (options?.signal) {
      options.signal.removeEventListener("abort", onCallerAbort);
    }
  }
}

export function getHealth(options?: ApiRequestOptions): Promise<HealthResponse> {
  return requestJson<HealthResponse>("/healthz", { method: "GET" }, options);
}

export function searchStops(
  params: {
    q: string;
    origin?: number | null;
    limit?: number;
    offset?: number;
  },
  options?: ApiRequestOptions
): Promise<StopSearchResponse> {
  return requestJson<StopSearchResponse>(
    "/v1/stops",
    {
      method: "GET",
      query: {
        q: params.q,
        origin: params.origin ?? undefined,
        limit: params.limit ?? 5,
        offset: params.offset ?? 0,
      },
    },
    options
  );
}

export function discoverCandidates(
  payload: CandidateRequestPayload,
  options?: ApiRequestOptions
): Promise<CandidatesResponse> {
  return requestJson<CandidatesResponse>(
    "/v1/candidates",
    {
      method: "POST",
      body: payload,
    },
    options
  );
}

export function compareRoutes(
  payload: ComparisonRequestPayload,
  options?: ApiRequestOptions
): Promise<ComparisonResponse> {
  return requestJson<ComparisonResponse>(
    "/v1/comparisons",
    {
      method: "POST",
      body: payload,
    },
    options
  );
}

export function getExample(
  name: DemoFixtureName,
  params?: {
    preference?: Preference;
    weather?: WeatherFilter;
  },
  options?: ApiRequestOptions
): Promise<ComparisonResponse> {
  return requestJson<ComparisonResponse>(
    `/v1/examples/${encodeURIComponent(name)}`,
    {
      method: "GET",
      query: {
        preference: params?.preference ?? "reliable",
        weather: params?.weather ?? "all",
      },
      isDemoEndpoint: true,
    },
    options
  );
}
