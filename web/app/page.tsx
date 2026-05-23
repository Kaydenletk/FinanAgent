"use client";

import { useState } from "react";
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
import { Empty } from "@/components/Section";

export default function Page() {
  const [result, setResult] = useState<AskResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(false);

  async function run(q: string, ticker: string | null) {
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
        <Empty>
          Enter a query above and press <code>Run</code> to execute the audited analyst loop.
        </Empty>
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
