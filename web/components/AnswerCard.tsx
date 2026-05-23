import { Activity } from "lucide-react";

export function AnswerCard({
  answer,
  ticker,
}: {
  answer: string;
  ticker: string | null;
}) {
  return (
    <div className="fa-section mb-3">
      <div className="fa-section-head">
        <Activity size={14} className="text-muted" aria-hidden="true" />
        <span className="title">Analyst response</span>
        <span className="count">ticker: {ticker ?? "auto"}</span>
      </div>
      <div className="px-4 py-3.5 border-l-[3px] border-l-amber text-ink text-[14px] leading-[1.6]">
        {answer ? (
          <FormattedAnswer text={answer} />
        ) : (
          <span className="text-dim font-mono text-[12px]">No answer produced.</span>
        )}
      </div>
    </div>
  );
}

// Minimal markdown-ish renderer — bold **x**, inline `code`, citation [chunk:id]
function FormattedAnswer({ text }: { text: string }) {
  const parts: React.ReactNode[] = [];
  const regex = /(\*\*[^*]+\*\*|`[^`]+`|\[chunk:[^\]]+\])/g;
  let last = 0;
  let key = 0;
  for (const m of text.matchAll(regex)) {
    const i = m.index ?? 0;
    if (i > last) parts.push(text.slice(last, i));
    const tok = m[0];
    if (tok.startsWith("**")) parts.push(<strong key={key++}>{tok.slice(2, -2)}</strong>);
    else if (tok.startsWith("`"))
      parts.push(
        <code key={key++} className="bg-panel-3 text-amber px-1 py-0.5 rounded text-[12px]">
          {tok.slice(1, -1)}
        </code>,
      );
    else
      parts.push(
        <span key={key++} className="text-cyan font-mono text-[11px]">
          {tok}
        </span>,
      );
    last = i + tok.length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return <p className="m-0">{parts}</p>;
}
