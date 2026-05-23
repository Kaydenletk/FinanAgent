"use client";

import { useState } from "react";
import { Sparkles } from "lucide-react";
import type { AskResponse } from "@/lib/types";
import { api } from "@/lib/api";
import { Header } from "@/components/Header";
import { QueryBar } from "@/components/QueryBar";
import { KpiStrip } from "@/components/KpiStrip";
import { AuditPanel } from "@/components/AuditPanel";
import { AnswerCard } from "@/components/AnswerCard";
import { KnowledgeGraph } from "@/components/KnowledgeGraph";
import { SourceList } from "@/components/SourceList";
import { CypherPanel } from "@/components/CypherPanel";
import { TracePanel } from "@/components/TracePanel";

// First-encounter empty state — recruiter clicks one chip and sees the audit
// loop work end-to-end with zero typing.
interface PresetQuery {
  question: string;
  ticker: string;
  label: string;
}

const PRESET_QUERIES: readonly PresetQuery[] = [
  {
    label: "Apple long-term debt + auditor",
    question: "What is Apple's long-term debt and which institutions are referenced as managing it?",
    ticker: "AAPL",
  },
  {
    label: "Microsoft revenue + auditor",
    question: "What is Microsoft's total revenue and who is its independent registered public accounting firm?",
    ticker: "MSFT",
  },
  {
    label: "Tesla supply chain risks",
    question: "Summarize Tesla's main risk factors related to supply chain.",
    ticker: "TSLA",
  },
];

export default function Page() {
  const [result, setResult] = useState<AskResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);

  async function run(q: string, ticker: string | null): Promise<void> {
    setIsLoading(true);
    setError(null);
    try {
      const res = await api.ask(q, ticker);
      setResult(res);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Unknown error");
      setResult(null);
    } finally {
      setIsLoading(false);
    }
  }

  return (
    <main className="max-w-[1600px] mx-auto px-4 pt-3 pb-6">
      <Header />
      <QueryBar onRun={run} isLoading={isLoading} />

      {error && (
        <div className="fa-empty text-discrepancy border-discrepancy/40 mb-3.5">
          API error: {error}
        </div>
      )}

      {!result && !isLoading && !error && (
        <div className="fa-section mb-3.5">
          <div className="fa-section-head">
            <Sparkles size={14} className="text-amber" aria-hidden="true" />
            <span className="title">Try a demo query</span>
            <span className="count">no typing required</span>
          </div>
          <div className="px-4 py-4 flex flex-wrap gap-2">
            {PRESET_QUERIES.map((p) => (
              <button
                key={p.label}
                type="button"
                onClick={() => run(p.question, p.ticker)}
                disabled={isLoading}
                className="font-mono text-[12px] px-3 py-2 rounded
                           bg-panel-2 border border-border text-ink
                           hover:border-amber hover:text-amber
                           transition-colors duration-200 cursor-pointer
                           disabled:opacity-50 disabled:cursor-not-allowed
                           inline-flex items-center gap-2"
              >
                <span className="text-dim">▸</span>
                <span className="text-amber font-semibold">{p.ticker}</span>
                <span>{p.label}</span>
              </button>
            ))}
          </div>
          <div className="px-4 pb-3 font-mono text-[10px] text-dim">
            Each query exercises the full pipeline:
            hybrid retrieval → Cypher → LLM draft → deterministic audit → (self-correct).
          </div>
        </div>
      )}

      {result && (
        <>
          <KpiStrip result={result} />
          <div className="grid grid-cols-12 gap-3">
            <div className="col-span-12 lg:col-span-3">
              <AuditPanel audit={result.audit} />
            </div>
            <div className="col-span-12 lg:col-span-6 flex flex-col gap-3">
              <AnswerCard answer={result.answer} ticker={result.ticker} />
              <KnowledgeGraph facts={result.graph_facts} ticker={result.ticker} />
              <SourceList chunks={result.vector_chunks} />
            </div>
            <div className="col-span-12 lg:col-span-3 flex flex-col gap-3">
              <TracePanel trace={result.trace} />
              <CypherPanel queries={result.cypher_used} />
            </div>
          </div>
        </>
      )}
    </main>
  );
}
