import { Activity } from "lucide-react";
import { Section, Empty } from "./Section";

export function TracePanel({ trace }: { trace: string[] }) {
  return (
    <Section icon={Activity} title="Execution trace" count={`${trace.length} steps`}>
      {trace.length === 0 ? (
        <Empty>No trace recorded.</Empty>
      ) : (
        <div className="font-mono text-[11px] text-muted leading-[1.55]">
          {trace.map((line, i) => (
            <div
              key={i}
              className="flex gap-2 py-0.5 border-b border-dashed border-border-soft last:border-b-0"
            >
              <span className="text-cyan">▸</span>
              <span>{line}</span>
            </div>
          ))}
        </div>
      )}
    </Section>
  );
}
