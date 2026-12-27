import * as fs from "fs";
import * as path from "path";
import {
  ApiClientError,
  buildApiUrl,
  compareRoutes,
  discoverCandidates,
  getExample,
  getHealth,
  normalizeApiBaseUrl,
  searchStops,
} from "../src/lib/api";

function makeJsonResponse(status: number, body: unknown): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    json: async () => body,
  } as unknown as Response;
}

function listFilesRecursive(dir: string): string[] {
  const results: string[] = [];
  for (const entry of fs.readdirSync(dir, { withFileTypes: true })) {
    const full = path.join(dir, entry.name);
    if (entry.isDirectory()) {
      results.push(...listFilesRecursive(full));
    } else if (entry.isFile()) {
      results.push(full);
    }
  }
  return results;
}

describe("API URL construction and normalization", () => {
  test("strips trailing slash and /v1 from base URL", () => {
    expect(normalizeApiBaseUrl("https://transit.example.org/")).toBe("https://transit.example.org");
    expect(normalizeApiBaseUrl("https://transit.example.org/v1")).toBe("https://transit.example.org");
    expect(normalizeApiBaseUrl("https://transit.example.org/v1/")).toBe("https://transit.example.org");
    expect(normalizeApiBaseUrl("")).toBe("http://127.0.0.1:8000");
  });

  test("builds parameterized URLs for stops and examples", () => {
    const stopsUrl = buildApiUrl(
      "/v1/stops",
      { q: "Azrieli", origin: 21472, limit: 5, offset: 5 },
      "https://api.example.org/v1/"
    );
    expect(stopsUrl).toBe(
      "https://api.example.org/v1/stops?q=Azrieli&origin=21472&limit=5&offset=5"
    );

    const exampleUrl = buildApiUrl(
      "/v1/examples/complete",
      { preference: "fastest", weather: "all" },
      "http://127.0.0.1:8000/"
    );
    expect(exampleUrl).toBe(
      "http://127.0.0.1:8000/v1/examples/complete?preference=fastest&weather=all"
    );
  });
});

describe("API client HTTP handling", () => {
  test("GET /healthz returns liveness status", async () => {
    const mockFetch = jest.fn(async () => makeJsonResponse(200, { status: "ok" }));
    const res = await getHealth({
      baseUrl: "http://127.0.0.1:8000",
      fetchImpl: mockFetch as unknown as typeof fetch,
    });
    expect(res).toEqual({ status: "ok" });
    expect(mockFetch).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/healthz",
      expect.objectContaining({ method: "GET" })
    );
  });

  test("GET /v1/stops forwards origin and pagination offset", async () => {
    const mockFetch = jest.fn(async () =>
      makeJsonResponse(200, {
        items: [{ stop_key: 20353, name: "HaHagana", city: "Tel Aviv" }],
        next_offset: 5,
      })
    );
    const res = await searchStops(
      { q: "HaHagana", origin: 21472, limit: 5, offset: 0 },
      { baseUrl: "http://127.0.0.1:8000", fetchImpl: mockFetch as unknown as typeof fetch }
    );
    expect(res.items).toHaveLength(1);
    expect(res.next_offset).toBe(5);
    expect(mockFetch).toHaveBeenCalledWith(
      "http://127.0.0.1:8000/v1/stops?q=HaHagana&origin=21472&limit=5&offset=0",
      expect.objectContaining({ method: "GET" })
    );
  });

  test("GET /v1/examples/complete returns 200 demo result and maps 404 to demo_disabled", async () => {
    const okFetch = jest.fn(async () =>
      makeJsonResponse(200, { source: "demo", fixture: "complete", status: "ok" })
    );
    const okRes = await getExample(
      "complete",
      { preference: "reliable", weather: "all" },
      { baseUrl: "http://127.0.0.1:8000", fetchImpl: okFetch as unknown as typeof fetch }
    );
    expect(okRes.source).toBe("demo");
    expect(okRes.fixture).toBe("complete");

    const disabledFetch = jest.fn(async () =>
      makeJsonResponse(404, { detail: "Demo fixtures are disabled." })
    );
    await expect(
      getExample(
        "sparse",
        { preference: "reliable" },
        { baseUrl: "http://127.0.0.1:8000", fetchImpl: disabledFetch as unknown as typeof fetch }
      )
    ).rejects.toMatchObject({
      name: "ApiClientError",
      kind: "demo_disabled",
      status: 404,
    });
  });

  test("POST /v1/comparisons decodes 422 field validation error (custom and Pydantic)", async () => {
    const custom422 = jest.fn(async () =>
      makeJsonResponse(422, {
        code: "equal_stops",
        field: "destination",
        detail: "Origin and destination must differ.",
      })
    );

    await expect(
      compareRoutes(
        {
          origin: 21472,
          destination: 21472,
          line_keys: [43959, 43399],
          weekday: "all",
          board_hour: 8,
          day_offset: 0,
          preference: "reliable",
          weather: "all",
        },
        { baseUrl: "http://127.0.0.1:8000", fetchImpl: custom422 as unknown as typeof fetch }
      )
    ).rejects.toMatchObject({
      kind: "validation",
      status: 422,
      code: "equal_stops",
      field: "destination",
    });

    const pydantic422 = jest.fn(async () =>
      makeJsonResponse(422, {
        detail: [
          {
            loc: ["body", "board_hour"],
            msg: "Input should be less than or equal to 23",
            type: "less_than_equal",
          },
        ],
      })
    );

    await expect(
      discoverCandidates(
        {
          origin: 21472,
          destination: 20353,
          weekday: "all",
          board_hour: 25,
          day_offset: 0,
        },
        { baseUrl: "http://127.0.0.1:8000", fetchImpl: pydantic422 as unknown as typeof fetch }
      )
    ).rejects.toMatchObject({
      kind: "validation",
      status: 422,
      field: "board_hour",
    });
  });

  test("POST /v1/comparisons decodes 503 temporarily_unavailable", async () => {
    const unavailableFetch = jest.fn(async () =>
      makeJsonResponse(503, {
        code: "temporarily_unavailable",
        detail: "Transit comparison data is temporarily unavailable.",
      })
    );

    await expect(
      compareRoutes(
        {
          origin: 21472,
          destination: 20353,
          line_keys: [43959, 43399],
          weekday: "all",
          board_hour: 8,
          day_offset: 0,
          preference: "reliable",
          weather: "all",
        },
        {
          baseUrl: "http://127.0.0.1:8000",
          fetchImpl: unavailableFetch as unknown as typeof fetch,
        }
      )
    ).rejects.toMatchObject({
      kind: "unavailable",
      status: 503,
      code: "temporarily_unavailable",
    });
  });

  test("enforces bounded timeout via AbortController", async () => {
    const hangingFetch = jest.fn((_url: string, init?: RequestInit) => {
      return new Promise<Response>((_resolve, reject) => {
        init?.signal?.addEventListener("abort", () => {
          const err = new Error("Aborted");
          err.name = "AbortError";
          reject(err);
        });
      });
    });

    await expect(
      getHealth({
        baseUrl: "http://127.0.0.1:8000",
        timeoutMs: 25,
        fetchImpl: hangingFetch as unknown as typeof fetch,
      })
    ).rejects.toMatchObject({
      kind: "timeout",
      code: "request_timeout",
    });
  });

  test("respects external AbortSignal and classifies network failure cleanly", async () => {
    const callerController = new AbortController();
    const slowFetch = jest.fn((_url: string, init?: RequestInit) => {
      return new Promise<Response>((_resolve, reject) => {
        init?.signal?.addEventListener("abort", () => {
          const err = new Error("Aborted");
          err.name = "AbortError";
          reject(err);
        });
      });
    });

    const promise = getHealth({
      baseUrl: "http://127.0.0.1:8000",
      signal: callerController.signal,
      timeoutMs: 5_000,
      fetchImpl: slowFetch as unknown as typeof fetch,
    });
    callerController.abort();

    await expect(promise).rejects.toMatchObject({
      kind: "aborted",
      code: "request_aborted",
    });

    const offlineFetch = jest.fn(async () => {
      throw new TypeError("Network request failed");
    });

    await expect(
      getHealth({
        baseUrl: "http://127.0.0.1:8000",
        fetchImpl: offlineFetch as unknown as typeof fetch,
      })
    ).rejects.toBeInstanceOf(ApiClientError);
    await expect(
      getHealth({
        baseUrl: "http://127.0.0.1:8000",
        fetchImpl: offlineFetch as unknown as typeof fetch,
      })
    ).rejects.toMatchObject({
      kind: "network",
      code: "network_error",
    });
  });
});

describe("Static bundle security & architecture invariants", () => {
  test("zero secrets, provider URLs, or client-side sorting in mobile/src and mobile/app", () => {
    const mobileRoot = path.resolve(__dirname, "..");
    const sourceFiles = [
      ...listFilesRecursive(path.join(mobileRoot, "src")),
      ...listFilesRecursive(path.join(mobileRoot, "app")),
    ];
    expect(sourceFiles.length).toBeGreaterThan(0);

    const forbiddenPatterns: RegExp[] = [
      /archive-api\.open-meteo\.com/i,
      /api\.open-meteo\.com/i,
      /open-bus-stride-api/i,
      /stride-backend/i,
      /postgres(?:ql)?:\/\//i,
      /mongodb(?:\+srv)?:\/\//i,
      /DWH_ANALYST_PASSWORD/i,
      /DWH_HOST/i,
      /eas\.projectId/i,
      /\.sort\s*\(/,
    ];

    for (const filePath of sourceFiles) {
      const content = fs.readFileSync(filePath, "utf8");
      for (const pattern of forbiddenPatterns) {
        expect({ filePath, matched: pattern.test(content), pattern: pattern.source }).toEqual({
          filePath,
          matched: false,
          pattern: pattern.source,
        });
      }

      // Only `process.env.EXPO_PUBLIC_API_URL` is permitted anywhere in app bundle source.
      const envMatches = content.match(/process\.env\.[A-Z0-9_]+/g) ?? [];
      for (const expr of envMatches) {
        expect(expr).toBe("process.env.EXPO_PUBLIC_API_URL");
      }
    }

    // Verify app.json has zero expo.dev / EAS projectId or push credentials.
    const appJsonText = fs.readFileSync(path.join(mobileRoot, "app.json"), "utf8");
    const appJson = JSON.parse(appJsonText) as { expo?: { extra?: { eas?: unknown } } };
    expect(appJson.expo?.extra?.eas).toBeUndefined();
    expect(appJsonText).not.toMatch(/projectId/i);
  });
});
