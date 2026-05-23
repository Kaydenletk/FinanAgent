import type { AskResponse, BenchmarkSummary, HealthResponse } from "./types";

async function jsonFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    ...init,
    headers: { "Content-Type": "application/json", ...(init?.headers ?? {}) },
  });
  if (!res.ok) {
    const body = await res.text();
    throw new Error(`API ${res.status}: ${body}`);
  }
  return (await res.json()) as T;
}

export const api = {
  health: () => jsonFetch<HealthResponse>("/api/health"),
  ask: (question: string, ticker?: string | null) =>
    jsonFetch<AskResponse>("/api/ask", {
      method: "POST",
      body: JSON.stringify({ question, ticker: ticker || null }),
    }),
  benchmark: () => jsonFetch<BenchmarkSummary>("/api/benchmarks/financebench"),
};
