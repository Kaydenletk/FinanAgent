import { Code2 } from "lucide-react";
import { Section, Empty } from "./Section";

const KW = [
  "MATCH", "RETURN", "WHERE", "LIMIT", "ORDER", "WITH",
  "AS", "OPTIONAL", "AND", "OR", "NOT",
];

function highlight(cypher: string) {
  const parts: React.ReactNode[] = [];
  const regex = new RegExp(`\\b(${KW.join("|")})\\b`, "g");
  let last = 0;
  let key = 0;
  for (const m of cypher.matchAll(regex)) {
    const i = m.index ?? 0;
    if (i > last) parts.push(cypher.slice(last, i));
    parts.push(
      <span key={key++} className="text-accent font-semibold">{m[0]}</span>,
    );
    last = i + m[0].length;
  }
  if (last < cypher.length) parts.push(cypher.slice(last));
  return parts;
}

export function CypherPanel({ queries }: { queries: string[] }) {
  return (
    <Section icon={Code2} title="Cypher queries" count={queries.length}>
      {queries.length === 0 ? (
        <Empty>No Cypher executed.</Empty>
      ) : (
        queries.map((c, i) => (
          <pre key={i} className="fa-cypher">{highlight(c)}</pre>
        ))
      )}
    </Section>
  );
}
