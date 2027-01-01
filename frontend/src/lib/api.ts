/** The only module that talks to Flask. Same-origin, cookie session, CSRF. */
import { QueryClient, useQuery, type UseQueryResult } from "@tanstack/react-query";

// API payloads are large and vary by provider, so pages read them loosely.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Json = any;

export interface Session {
  authenticated: boolean;
  user: { id: number; username: string } | null;
  csrf_token: string;
  oauth_providers: string[];
}

export class ApiError extends Error {
  constructor(message: string, readonly status: number, readonly body: Json) {
    super(message);
  }
}

export const SESSION_KEY = ["/api/auth/session"];

export const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      networkMode: "always", // offline requests are answered by the service worker
      staleTime: 10_000,
      refetchOnWindowFocus: false,
      retry: (count, error) => count < 1 && !(error instanceof ApiError && error.status < 500),
    },
  },
});

async function request(method: string, path: string, body?: unknown): Promise<Json> {
  const headers: Record<string, string> = { Accept: "application/json" };
  let payload: BodyInit | undefined;
  if (body instanceof FormData) payload = body;
  else if (body !== undefined) {
    headers["Content-Type"] = "application/json";
    payload = JSON.stringify(body);
  }
  if (method !== "GET") {
    const session = await queryClient.ensureQueryData<Session>({ queryKey: SESSION_KEY, queryFn: () => api.get(SESSION_KEY[0]) });
    headers["X-CSRF-Token"] = session.csrf_token;
  }
  let res: Response;
  try {
    res = await fetch(path, { method, headers, body: payload, credentials: "same-origin" });
  } catch {
    throw new ApiError("Cannot reach the server. Check that the Flask backend is running.", 0, null);
  }
  const data = await res.json().catch(() => null);
  // A gateway error without JSON comes from the proxy, not from Flask.
  if (!data && [500, 502, 503, 504].includes(res.status) && path.startsWith("/api/auth/"))
    throw new ApiError("The backend is not answering yet. With live data, its first start downloads prices and can take several minutes. This page connects by itself when it is ready.", res.status, null);
  if (!res.ok) {
    // An expired session on any call sends the user back to the login page.
    if (res.status === 401 && !path.startsWith("/api/auth/") && data?.error === "Login required")
      void queryClient.invalidateQueries({ queryKey: SESSION_KEY });
    throw new ApiError(data?.error || `Request failed (HTTP ${res.status})`, res.status, data);
  }
  return data;
}

export const api = {
  get: (path: string) => request("GET", path),
  post: (path: string, body?: unknown) => request("POST", path, body),
  put: (path: string, body?: unknown) => request("PUT", path, body),
  patch: (path: string, body?: unknown) => request("PATCH", path, body),
  del: (path: string, body?: unknown) => request("DELETE", path, body),
};

/** GET with caching. Pass null to skip; `every` polls in milliseconds. */
export function useApi(path: string | null, opts: { every?: number; keep?: boolean } = {}): UseQueryResult<Json, Error> {
  return useQuery<Json, Error>({
    queryKey: [path],
    queryFn: () => api.get(path!),
    enabled: path !== null,
    refetchInterval: opts.every,
    placeholderData: opts.keep ? (prev: Json) => prev : undefined,
  });
}

/** Refetch every cached GET whose path starts with one of the prefixes. */
export const refresh = (...prefixes: string[]) =>
  queryClient.invalidateQueries({
    predicate: (q) => prefixes.some((p) => String(q.queryKey[0]).startsWith(p)),
  });

/** Query string without empty, null or false values. */
export function qs(params: Record<string, unknown>): string {
  const out = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== "" && v != null && v !== false) out.set(k, String(v));
  return out.toString();
}

export function downloadJson(data: unknown, filename: string) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  a.click();
  URL.revokeObjectURL(url);
}

export interface NiftyEngineOutput {
  version: string;
  engine: string;
  horizon: string;
  origin_ts: string;
  target_ts: string;
  classification: string;
  probabilities: Record<string, number> | null;
  range: { low: number | null; high: number | null; units: string };
  supporting_evidence: string[];
  contradictory_evidence: string[];
  invalidation_rule: string;
  freshness: string;
  experimental: boolean;
  calibrated: boolean;
  orders_allowed?: boolean;
}

export interface NiftyEnginesResponse {
  version: string;
  experimental: boolean;
  calibrated: boolean;
  orders_allowed: boolean;
  filters: { horizon: string; regime: string; version: string };
  engines: NiftyEngineOutput[];
  source_counts: { real: number; simulated: number; research_only: number };
  ledger: {
    decision: "SHIP" | "REJECT" | "BLOCKED";
    reason?: string;
    shadow_only: boolean;
    production_enabled: boolean;
    baseline: Record<string, number | string | null>;
    candidate: Record<string, number | string | null>;
  };
}
