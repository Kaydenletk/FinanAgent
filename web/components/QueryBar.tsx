"use client";

import { useState, type FormEvent } from "react";
import useSWR from "swr";
import { Play, Loader2 } from "lucide-react";
import { api } from "@/lib/api";

export function QueryBar({
  onRun,
  isLoading,
}: {
  onRun: (q: string, ticker: string | null) => void;
  isLoading: boolean;
}) {
  const [q, setQ] = useState(
    "Summarize Apple debt exposure and which institutions manage its liabilities."
  );
  const [ticker, setTicker] = useState<string>("ANY");
  const { data } = useSWR("/api/health", api.health, { revalidateOnFocus: false });
  const tickers = ["ANY", ...(data?.tickers ?? [])];

  function submit(e: FormEvent) {
    e.preventDefault();
    if (!q.trim() || isLoading) return;
    onRun(q.trim(), ticker === "ANY" ? null : ticker);
  }

  return (
    <form onSubmit={submit} className="flex items-center gap-2 mb-3.5">
      <label className="sr-only" htmlFor="ticker">Ticker</label>
      <select
        id="ticker"
        value={ticker}
        onChange={(e) => setTicker(e.target.value)}
        className="font-mono text-[12px] bg-panel-2 border border-border rounded px-2.5 py-2 text-ink min-w-[100px]"
      >
        {tickers.map((t) => (
          <option key={t} value={t}>{t}</option>
        ))}
      </select>

      <label className="sr-only" htmlFor="query">Analyst query</label>
      <input
        id="query"
        value={q}
        onChange={(e) => setQ(e.target.value)}
        placeholder="Analyst query (e.g. Apple long-term debt by section)"
        className="flex-1 font-mono text-[13px] bg-panel-2 border border-border rounded px-3 py-2 text-ink placeholder-dim focus:border-amber focus:shadow-amber outline-none transition"
      />

      <button
        type="submit"
        disabled={isLoading || !q.trim()}
        className="font-mono uppercase tracking-[0.06em] text-[11px] font-semibold bg-amber text-bg px-4 py-2 rounded disabled:opacity-50 hover:brightness-110 transition-[filter] inline-flex items-center gap-1.5 cursor-pointer disabled:cursor-not-allowed"
      >
        {isLoading ? <Loader2 size={13} className="animate-spin" /> : <Play size={13} />}
        {isLoading ? "Running" : "Run"}
      </button>
    </form>
  );
}
