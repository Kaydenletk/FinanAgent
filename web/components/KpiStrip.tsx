import type { AskResponse } from "@/lib/types";
import clsx from "clsx";

function Kpi({
  label,
  value,
  unit,
  variant,
}: {
  label: string;
  value: string;
  unit?: string;
  variant: "verified" | "discrepancy" | "amber" | "accent" | "cyan";
}) {
  const borderClass = {
    verified: "border-l-verified",
    discrepancy: "border-l-discrepancy",
    amber: "border-l-amber",
    accent: "border-l-accent",
    cyan: "border-l-cyan",
  }[variant];

  return (
    <div className={clsx("fa-kpi", borderClass)}>
      <div className="label">{label}</div>
      <div className="value">
        {value}
        {unit && <span className="unit">{unit}</span>}
      </div>
    </div>
  );
}

export function KpiStrip({ result }: { result: AskResponse }) {
  const h = (result.audit?.hallucination_score ?? 0) * 100;
  const p = (result.audit?.context_precision ?? 0) * 100;
  const findings = result.audit?.findings ?? [];
  const verified = findings.filter((f) => f.status === "verified").length;

  return (
    <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-2 mb-3.5">
      <Kpi
        label="Hallucination"
        value={h.toFixed(1)}
        unit="%"
        variant={h === 0 ? "verified" : h >= 50 ? "discrepancy" : "amber"}
      />
      <Kpi
        label="Ctx precision"
        value={p.toFixed(1)}
        unit="%"
        variant={p >= 80 ? "verified" : "amber"}
      />
      <Kpi label="Iterations" value={String(result.iterations)} unit="/2" variant="amber" />
      <Kpi label="Claims" value={`${verified}/${findings.length}`} variant="verified" />
      <Kpi label="Chunks" value={String(result.vector_chunks.length)} variant="cyan" />
      <Kpi label="Cypher" value={String(result.cypher_used.length)} variant="accent" />
    </div>
  );
}
