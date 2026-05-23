// Wire types mirror finagent/api/schemas.py — keep in sync.

export type FindingStatus = "verified" | "discrepancy" | "unsupported";

export interface Claim {
  text: string;
  metric_value: number | null;
  metric_unit: string | null;
  entity: string | null;
  citation_chunk_ids: string[];
}

export interface Finding {
  claim: Claim;
  status: FindingStatus;
  note: string;
}

export interface Audit {
  findings: Finding[];
  hallucination_score: number;   // 0..1
  context_precision: number;     // 0..1
  needs_correction: boolean;
}

export interface VectorChunk {
  chunk_id: string;
  filing_id: string;
  ticker: string;
  page: number;
  section: string;
  text: string;
  score: number;
}

export type GraphFactKind = "metric" | "relation" | "freeform";

export interface GraphFact {
  kind: GraphFactKind;
  rel?: string | null;
  metric?: string | null;
  value?: number | string | null;
  unit?: string | null;
  metric_kind?: string | null;
  name?: string | null;
  labels?: string[] | null;
}

export interface AskResponse {
  question: string;
  ticker: string | null;
  answer: string;
  audit: Audit | null;
  vector_chunks: VectorChunk[];
  graph_facts: GraphFact[];
  cypher_used: string[];
  trace: string[];
  iterations: number;
}

export interface HealthResponse {
  status: "ok" | "degraded";
  neo4j: "ok" | "down";
  qdrant: "ok" | "down";
  model: string;
  tickers: string[];
}

export interface BenchmarkSummary {
  run_id: string;
  name: string;
  n_items: number;
  numeric_accuracy: number;       // 0..1
  exact_accuracy: number;
  audit_verified_rate: number;
  mean_hallucination_score: number;
  mean_iterations: number;
  baseline_label: string;
  baseline_accuracy: number;
}
