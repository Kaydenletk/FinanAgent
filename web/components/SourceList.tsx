import { FileText } from "lucide-react";
import { Section, Empty } from "./Section";
import type { VectorChunk } from "@/lib/types";

export function SourceList({ chunks }: { chunks: VectorChunk[] }) {
  return (
    <Section icon={FileText} title="Source attributions" count={`${chunks.length} chunks`}>
      {chunks.length === 0 ? (
        <Empty>No chunks retrieved.</Empty>
      ) : (
        chunks.slice(0, 8).map((c) => {
          const shortCid = c.chunk_id.includes("::")
            ? c.chunk_id.split("::").at(-1)
            : c.chunk_id.slice(-12);
          return (
            <div key={c.chunk_id} className="fa-chunk">
              <div className="flex items-center gap-2 font-mono text-[10px] text-muted mb-1">
                <span className="text-amber font-semibold">{c.ticker}</span>
                <span className="text-cyan">{c.section}</span>
                <span className="text-dim">p.{c.page}</span>
                <span className="text-ink font-semibold ml-auto">{c.score.toFixed(3)}</span>
                <span className="text-dim">#{shortCid}</span>
              </div>
              <div className="text-[12px] leading-[1.45] text-muted">
                {c.text.length > 320 ? c.text.slice(0, 320) + "…" : c.text}
              </div>
            </div>
          );
        })
      )}
    </Section>
  );
}
