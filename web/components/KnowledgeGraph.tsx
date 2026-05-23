"use client";

import { useMemo } from "react";
import ReactFlow, {
  Background,
  Controls,
  type Edge,
  type Node,
  MarkerType,
} from "reactflow";
import "reactflow/dist/style.css";
import { Network } from "lucide-react";
import { Section, Empty } from "./Section";
import type { GraphFact } from "@/lib/types";

const MAX_FACTS = 18;
const MAX_PER_GROUP = 5;
const COL_SPACING = 220;
const ROW_SPACING = 70;
const HEADER_Y_OFFSET = -120;
const FIRST_ROW_Y_OFFSET = 70;
const CENTER_X = 400;
const CENTER_Y = 240;

const REL_PRIORITY: Record<string, number> = {
  HAS_REVENUE: 0,
  HAS_EXPENSE: 1,
  HAS_LIABILITY: 2,
  HAS_ASSET: 3,
  AUDITED_BY: 4,
  EXPOSED_TO: 5,
  OPERATES_IN: 6,
  EMPLOYS: 7,
  FILED: 8,
  MENTIONS: 9,
};

const REL_COLOR: Record<string, string> = {
  HAS_REVENUE: "#10B981",
  HAS_EXPENSE: "#F97316",
  HAS_LIABILITY: "#EF4444",
  HAS_ASSET: "#06B6D4",
  AUDITED_BY: "#A855F7",
  EXPOSED_TO: "#EAB308",
  OPERATES_IN: "#3B82F6",
  EMPLOYS: "#EC4899",
  FILED: "#94A3B8",
};

function colorFor(rel: string): string {
  return REL_COLOR[rel] ?? "#06B6D4";
}

function formatValue(value: number | string | null | undefined, unit?: string | null): string {
  if (value === null || value === undefined || value === "") return "";
  const n = typeof value === "string" ? Number(value) : value;
  if (Number.isFinite(n) && Math.abs(n) >= 1_000) {
    const abs = Math.abs(n);
    const sign = n < 0 ? "-" : "";
    let scaled: string;
    if (abs >= 1e12) scaled = `${(n / 1e12).toFixed(2)}T`;
    else if (abs >= 1e9) scaled = `${(n / 1e9).toFixed(2)}B`;
    else if (abs >= 1e6) scaled = `${(n / 1e6).toFixed(1)}M`;
    else if (abs >= 1e3) scaled = `${(n / 1e3).toFixed(1)}K`;
    else scaled = String(n);
    const isUsd = (unit ?? "").toUpperCase() === "USD";
    return isUsd ? `${sign}$${scaled.replace("-", "")}` : `${scaled}${unit ? " " + unit : ""}`;
  }
  return `${value}${unit ? " " + unit : ""}`;
}

function truncate(s: string, max = 22): string {
  return s.length <= max ? s : s.slice(0, max - 1) + "…";
}

function factKey(f: GraphFact, i: number): string {
  const name = f.metric ?? f.name ?? `f-${i}`;
  return `${f.kind}::${f.rel ?? "NONE"}::${name}`;
}

function factLabel(f: GraphFact): string {
  const name = f.metric ?? f.name ?? "";
  const valueStr = formatValue(f.value, f.unit);
  return valueStr ? `${truncate(name)}\n${valueStr}` : truncate(name);
}

export function KnowledgeGraph({
  facts,
  ticker,
}: {
  facts: GraphFact[];
  ticker: string | null;
}) {
  const { nodes, edges } = useMemo(() => {
    if (facts.length === 0 || !ticker) return { nodes: [], edges: [] };

    // Group by relation type. Backend already deduped, but be defensive.
    const groups = new Map<string, GraphFact[]>();
    const seen = new Set<string>();
    for (const f of facts.slice(0, MAX_FACTS)) {
      const name = f.metric ?? f.name;
      const rel = f.rel ?? "OTHER";
      if (!name) continue;
      const dedupKey = `${rel}::${name}`;
      if (seen.has(dedupKey)) continue;
      seen.add(dedupKey);
      const bucket = groups.get(rel) ?? [];
      if (bucket.length >= MAX_PER_GROUP) continue;
      bucket.push(f);
      groups.set(rel, bucket);
    }

    const rels = Array.from(groups.keys()).sort(
      (a, b) => (REL_PRIORITY[a] ?? 99) - (REL_PRIORITY[b] ?? 99) || a.localeCompare(b)
    );
    const colCount = rels.length;
    const colOffset = (colCount - 1) / 2;

    const nodes: Node[] = [
      {
        id: ticker,
        position: { x: CENTER_X - 50, y: CENTER_Y - 18 },
        data: { label: ticker },
        draggable: true,
        style: {
          background: "#F59E0B",
          color: "#0A0E1A",
          border: "1px solid #F59E0B",
          fontFamily: '"Fira Code", monospace',
          fontWeight: 700,
          fontSize: 13,
          padding: "8px 18px",
          borderRadius: 999,
          minWidth: 80,
          textAlign: "center" as const,
        },
      },
    ];
    const edges: Edge[] = [];

    rels.forEach((rel, colIdx) => {
      const x = CENTER_X + (colIdx - colOffset) * COL_SPACING;
      const color = colorFor(rel);

      // Group header — single rel-type chip per column
      const headerId = `h::${rel}`;
      nodes.push({
        id: headerId,
        position: { x: x - 70, y: CENTER_Y + HEADER_Y_OFFSET },
        data: { label: rel.replace(/^HAS_/, "").replace(/_/g, " ") },
        draggable: false,
        selectable: false,
        style: {
          background: "transparent",
          color,
          border: `1px dashed ${color}33`,
          fontFamily: '"Fira Code", monospace',
          fontWeight: 600,
          fontSize: 10,
          letterSpacing: "0.08em",
          textTransform: "uppercase" as const,
          padding: "4px 10px",
          borderRadius: 4,
          width: 140,
          textAlign: "center" as const,
        },
      });
      edges.push({
        id: `e-h-${rel}`,
        source: ticker,
        target: headerId,
        type: "default",
        animated: false,
        style: { stroke: `${color}66`, strokeWidth: 1, strokeDasharray: "4 4" },
      });

      // Children stack vertically under header
      groups.get(rel)!.forEach((f, rowIdx) => {
        const id = factKey(f, colIdx * MAX_PER_GROUP + rowIdx);
        const y = CENTER_Y + FIRST_ROW_Y_OFFSET + rowIdx * ROW_SPACING;
        nodes.push({
          id,
          position: { x: x - 70, y },
          data: { label: factLabel(f) },
          draggable: true,
          style: {
            background: "#0F172A",
            color: "#F1F5F9",
            border: `1px solid ${color}`,
            fontFamily: '"Fira Code", monospace',
            fontSize: 11,
            lineHeight: 1.35,
            padding: "8px 10px",
            borderRadius: 6,
            whiteSpace: "pre-wrap" as const,
            textAlign: "center" as const,
            width: 140,
          },
        });
        edges.push({
          id: `e-${rel}-${rowIdx}`,
          source: headerId,
          target: id,
          type: "default",
          animated: false,
          style: { stroke: color, strokeWidth: 1.25 },
          markerEnd: { type: MarkerType.ArrowClosed, color },
        });
      });
    });

    return { nodes, edges };
  }, [facts, ticker]);

  return (
    <Section icon={Network} title="Knowledge map" count={`${facts.length} facts`}>
      {nodes.length === 0 ? (
        <Empty>No graph facts retrieved for this ticker.</Empty>
      ) : (
        <div style={{ height: 480 }} className="rounded border border-border-soft overflow-hidden">
          <ReactFlow
            nodes={nodes}
            edges={edges}
            fitView
            fitViewOptions={{ padding: 0.15 }}
            nodesDraggable
            nodesConnectable={false}
            elementsSelectable
            proOptions={{ hideAttribution: true }}
          >
            <Background gap={18} size={1} color="#1F2937" />
            <Controls showInteractive={false} />
          </ReactFlow>
        </div>
      )}
    </Section>
  );
}
