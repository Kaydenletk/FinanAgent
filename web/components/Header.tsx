"use client";

import useSWR from "swr";
import { TerminalSquare, Database, Cpu, Trophy } from "lucide-react";
import { api } from "@/lib/api";

export function Header() {
  const { data, error } = useSWR("/api/health", api.health, {
    refreshInterval: 15_000,
    revalidateOnFocus: false,
  });
  const { data: bench } = useSWR("/api/benchmarks/financebench", api.benchmark, {
    revalidateOnFocus: false,
    shouldRetryOnError: false,
  });

  const neoOk = data?.neo4j === "ok";
  const qdrOk = data?.qdrant === "ok";
  const dot = (ok: boolean) => (
    <span
      className={`inline-block w-1.5 h-1.5 rounded-full ${
        ok ? "bg-verified" : "bg-discrepancy"
      } animate-pulseDot`}
      aria-hidden="true"
    />
  );

  return (
    <div className="flex items-center justify-between px-3.5 py-2.5 bg-panel border border-border-soft rounded-md mb-3.5">
      <div className="flex items-center gap-2.5 font-mono text-[13px] tracking-[0.06em] font-semibold">
        <TerminalSquare size={16} className="text-amber" aria-hidden="true" />
        <span className="text-amber">FIN</span>
        <span className="text-ink">AGENT</span>
        <span className="text-dim mx-1">/</span>
        <span className="text-ink">ANALYST TERMINAL</span>
        <span className="text-dim mx-1">·</span>
        <span className="text-dim">v0.1</span>
      </div>
      <div className="flex items-center gap-2 font-mono text-[11px] text-muted">
        {bench && (
          <span
            className="fa-chip text-amber border-amber/40"
            title={`${bench.name} · ${bench.n_items} items · vs baseline ${(bench.baseline_accuracy * 100).toFixed(0)}% (${bench.baseline_label})`}
          >
            <Trophy size={11} aria-hidden="true" />
            FinanceBench{" "}
            <span className="text-ink font-semibold">
              {(bench.numeric_accuracy * 100).toFixed(0)}%
            </span>
            <span className="text-dim ml-1">
              vs {(bench.baseline_accuracy * 100).toFixed(0)}%
            </span>
          </span>
        )}
        <span
          className={`fa-chip ${
            error ? "text-discrepancy border-discrepancy/40" : neoOk ? "text-verified border-verified/40" : "text-discrepancy border-discrepancy/40"
          }`}
        >
          {dot(!error && neoOk)} NEO4J
        </span>
        <span className={`fa-chip ${qdrOk ? "text-verified border-verified/40" : "text-discrepancy border-discrepancy/40"}`}>
          {dot(!!qdrOk)} QDRANT
        </span>
        <span className="fa-chip">
          <Database size={11} aria-hidden="true" />
          {data?.tickers?.length ?? 0} tickers
        </span>
        <span className="fa-chip">
          <Cpu size={11} aria-hidden="true" />
          {data?.model ?? "—"}
        </span>
      </div>
    </div>
  );
}
