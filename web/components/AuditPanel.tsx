import clsx from "clsx";
import { ShieldCheck } from "lucide-react";
import { Section, Empty } from "./Section";
import type { Audit, FindingStatus } from "@/lib/types";

const statusBorder: Record<FindingStatus, string> = {
  verified: "border-l-verified",
  discrepancy: "border-l-discrepancy",
  unsupported: "border-l-unsupported",
};
const statusText: Record<FindingStatus, string> = {
  verified: "text-verified",
  discrepancy: "text-discrepancy",
  unsupported: "text-unsupported",
};

export function AuditPanel({ audit }: { audit: Audit | null }) {
  const findings = audit?.findings ?? [];
  const verified = findings.filter((f) => f.status === "verified").length;

  return (
    <Section
      icon={ShieldCheck}
      title="Audit findings"
      count={findings.length ? `${verified}/${findings.length} verified` : "—"}
    >
      {findings.length === 0 ? (
        <Empty>No audited claims for this query.</Empty>
      ) : (
        findings.map((f, i) => (
          <div key={i} className={clsx("fa-finding", statusBorder[f.status])}>
            <span
              className={clsx("mt-1.5 w-2 h-2 rounded-full block", {
                "bg-verified": f.status === "verified",
                "bg-discrepancy": f.status === "discrepancy",
                "bg-unsupported": f.status === "unsupported",
              })}
              aria-hidden="true"
            />
            <div>
              <div
                className={clsx(
                  "font-mono text-[10px] uppercase tracking-[0.08em]",
                  statusText[f.status],
                )}
              >
                {f.status}
              </div>
              <div className="text-ink text-[13px] mt-0.5 leading-snug">
                {f.claim.text}
              </div>
              {f.note && (
                <div className="text-muted text-[11px] mt-1 font-mono">
                  {f.note}
                </div>
              )}
            </div>
          </div>
        ))
      )}
    </Section>
  );
}
