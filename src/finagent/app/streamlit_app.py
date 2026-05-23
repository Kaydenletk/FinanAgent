"""FinAgent — data-dense analyst terminal.

Run: streamlit run src/finagent/app/streamlit_app.py

Design system (ui-ux-pro-max → fintech / data-dense dashboard):
  * Style:  data-dense dashboard, drill-down
  * Fonts:  Fira Code (mono) + Fira Sans (body)
  * Palette: dark navy bg, amber primary, semantic verified/discrepancy/unsupported colors
  * Effects: row highlight on hover, smooth 200ms transitions, status pulse
"""
from __future__ import annotations

from typing import Any

import streamlit as st
from streamlit_agraph import Config, Edge, Node, agraph

from finagent.agents.graph import run as run_agent
from finagent.agents.state import AuditReport
from finagent.config import get_settings
from finagent.storage.neo4j_client import Neo4jClient

# --------------------------------------------------------------------------- #
# Inline SVG icons (no emoji — per design-system anti-pattern list)           #
# --------------------------------------------------------------------------- #
ICON: dict[str, str] = {
    "activity": '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="22 12 18 12 15 21 9 3 6 12 2 12"/></svg>',
    "shield": '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>',
    "database": '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><ellipse cx="12" cy="5" rx="9" ry="3"/><path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3"/><path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5"/></svg>',
    "code": '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="16 18 22 12 16 6"/><polyline points="8 6 2 12 8 18"/></svg>',
    "search": '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/></svg>',
    "graph": '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><circle cx="6" cy="6" r="3"/><circle cx="18" cy="6" r="3"/><circle cx="12" cy="18" r="3"/><line x1="8.5" y1="7.5" x2="15.5" y2="7.5"/><line x1="7.5" y1="8.5" x2="11" y2="15.5"/><line x1="16.5" y1="8.5" x2="13" y2="15.5"/></svg>',
    "file": '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><polyline points="14 2 14 8 20 8"/></svg>',
    "terminal": '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><polyline points="4 17 10 11 4 5"/><line x1="12" y1="19" x2="20" y2="19"/></svg>',
    "dot": '<svg width="8" height="8" viewBox="0 0 8 8"><circle cx="4" cy="4" r="3.5" fill="currentColor"/></svg>',
    "play": '<svg width="14" height="14" viewBox="0 0 24 24" fill="currentColor"><polygon points="5 3 19 12 5 21 5 3"/></svg>',
}


CSS = """
<style>
  @import url('https://fonts.googleapis.com/css2?family=Fira+Code:wght@400;500;600;700&family=Fira+Sans:wght@300;400;500;600;700&display=swap');

  :root {
    --bg:           #0A0E1A;
    --panel:        #111827;
    --panel-2:      #1A2233;
    --panel-3:      #232E45;
    --border:       #2A3651;
    --border-soft:  #1F2937;
    --text:         #F1F5F9;
    --text-muted:   #94A3B8;
    --text-dim:     #64748B;
    --amber:        #F59E0B;
    --cyan:         #06B6D4;
    --verified:     #10B981;
    --discrepancy:  #EF4444;
    --unsupported:  #FBBF24;
    --accent:       #8B5CF6;
  }

  /* App shell */
  .stApp { background: var(--bg) !important; color: var(--text) !important; font-family: "Fira Sans", system-ui, sans-serif; }
  section[data-testid="stSidebar"] { background: var(--panel) !important; border-right: 1px solid var(--border-soft) !important; }
  [data-testid="stHeader"] { background: transparent !important; height: 0 !important; }
  .block-container { padding-top: 1.2rem !important; padding-bottom: 0.6rem !important; max-width: 1600px !important; }

  /* Mono numerics throughout */
  code, .mono { font-family: "Fira Code", ui-monospace, SFMono-Regular, monospace; font-feature-settings: "tnum" 1, "zero" 1; }

  /* Status header strip */
  .fa-header { display: flex; align-items: center; justify-content: space-between; padding: 10px 14px; background: var(--panel); border: 1px solid var(--border-soft); border-radius: 6px; margin-bottom: 14px; }
  .fa-brand  { display: flex; align-items: center; gap: 10px; font-family: "Fira Code", monospace; font-weight: 600; letter-spacing: 0.06em; font-size: 13px; color: var(--text); }
  .fa-brand .accent { color: var(--amber); }
  .fa-brand .pipe   { color: var(--text-dim); margin: 0 4px; }
  .fa-meta   { display: flex; align-items: center; gap: 8px; font-family: "Fira Code", monospace; font-size: 11px; color: var(--text-muted); }
  .fa-pill   { display: inline-flex; align-items: center; gap: 6px; padding: 3px 8px; background: var(--panel-2); border: 1px solid var(--border-soft); border-radius: 999px; color: var(--text-muted); }
  .fa-pill.ok    { color: var(--verified); border-color: rgba(16,185,129,0.35); }
  .fa-pill.down  { color: var(--discrepancy); border-color: rgba(239,68,68,0.35); }

  /* KPI strip */
  .fa-kpis { display: grid; grid-template-columns: repeat(6, 1fr); gap: 8px; margin-bottom: 14px; }
  .fa-kpi  { background: var(--panel); border: 1px solid var(--border-soft); border-left: 3px solid var(--cyan); border-radius: 4px; padding: 10px 12px; }
  .fa-kpi.amber       { border-left-color: var(--amber); }
  .fa-kpi.verified    { border-left-color: var(--verified); }
  .fa-kpi.discrepancy { border-left-color: var(--discrepancy); }
  .fa-kpi.accent      { border-left-color: var(--accent); }
  .fa-kpi .label { font-family: "Fira Code", monospace; font-size: 10px; letter-spacing: 0.08em; color: var(--text-dim); text-transform: uppercase; margin-bottom: 4px; }
  .fa-kpi .value { font-family: "Fira Code", monospace; font-size: 22px; font-weight: 600; color: var(--text); font-feature-settings: "tnum"; }
  .fa-kpi .unit  { font-size: 11px; color: var(--text-muted); margin-left: 3px; }

  /* Panel section */
  .fa-section { background: var(--panel); border: 1px solid var(--border-soft); border-radius: 6px; padding: 0; margin-bottom: 12px; overflow: hidden; }
  .fa-section-head { display: flex; align-items: center; gap: 8px; padding: 8px 12px; border-bottom: 1px solid var(--border-soft); background: var(--panel-2); }
  .fa-section-head .title { font-family: "Fira Code", monospace; font-size: 11px; letter-spacing: 0.1em; text-transform: uppercase; color: var(--text); }
  .fa-section-head .count { font-family: "Fira Code", monospace; font-size: 10px; color: var(--text-dim); margin-left: auto; }
  .fa-section-body { padding: 10px 12px; }

  /* Audit findings list */
  .fa-finding { display: grid; grid-template-columns: 14px 1fr; gap: 10px; padding: 8px 10px; border-radius: 4px; border-left: 3px solid var(--border-soft); margin-bottom: 6px; background: var(--panel-2); transition: background 200ms ease; cursor: default; }
  .fa-finding:hover { background: var(--panel-3); }
  .fa-finding .status-dot { margin-top: 6px; }
  .fa-finding.verified    { border-left-color: var(--verified); }
  .fa-finding.discrepancy { border-left-color: var(--discrepancy); }
  .fa-finding.unsupported { border-left-color: var(--unsupported); }
  .fa-finding .status-dot.verified    { color: var(--verified); }
  .fa-finding .status-dot.discrepancy { color: var(--discrepancy); }
  .fa-finding .status-dot.unsupported { color: var(--unsupported); }
  .fa-finding .badge { font-family: "Fira Code", monospace; font-size: 10px; letter-spacing: 0.08em; text-transform: uppercase; }
  .fa-finding .badge.verified    { color: var(--verified); }
  .fa-finding .badge.discrepancy { color: var(--discrepancy); }
  .fa-finding .badge.unsupported { color: var(--unsupported); }
  .fa-finding .claim { color: var(--text); font-size: 13px; margin-top: 3px; line-height: 1.4; }
  .fa-finding .note  { color: var(--text-muted); font-size: 11px; margin-top: 4px; font-family: "Fira Code", monospace; }

  /* Source chunk cards */
  .fa-chunk { background: var(--panel-2); border: 1px solid var(--border-soft); border-radius: 4px; padding: 9px 11px; margin-bottom: 6px; transition: background 200ms ease, border-color 200ms ease; cursor: default; }
  .fa-chunk:hover { background: var(--panel-3); border-color: var(--border); }
  .fa-chunk .meta { display: flex; align-items: center; gap: 8px; font-family: "Fira Code", monospace; font-size: 10px; color: var(--text-muted); margin-bottom: 4px; }
  .fa-chunk .meta .ticker { color: var(--amber); font-weight: 600; }
  .fa-chunk .meta .section { color: var(--cyan); }
  .fa-chunk .meta .page    { color: var(--text-dim); }
  .fa-chunk .meta .cid     { color: var(--text-dim); margin-left: auto; }
  .fa-chunk .meta .score   { color: var(--text); font-weight: 600; }
  .fa-chunk .text { font-size: 12px; line-height: 1.45; color: var(--text-muted); }

  /* Trace lines */
  .fa-trace { font-family: "Fira Code", monospace; font-size: 11px; color: var(--text-muted); line-height: 1.55; }
  .fa-trace .step { display: flex; gap: 8px; padding: 3px 0; border-bottom: 1px dashed var(--border-soft); }
  .fa-trace .step:last-child { border-bottom: 0; }
  .fa-trace .marker { color: var(--cyan); }

  /* Answer container */
  .fa-answer { background: var(--panel); border: 1px solid var(--border-soft); border-left: 3px solid var(--amber); border-radius: 6px; padding: 14px 18px; margin-bottom: 12px; color: var(--text); font-size: 14px; line-height: 1.55; }
  .fa-answer p { margin: 0 0 8px 0; }
  .fa-answer code { background: var(--panel-3); padding: 1px 5px; border-radius: 3px; font-size: 12px; color: var(--amber); }

  /* Cypher block */
  .fa-cypher { font-family: "Fira Code", monospace; font-size: 11px; color: var(--text); background: #060912; border: 1px solid var(--border-soft); border-radius: 4px; padding: 8px 10px; margin-bottom: 6px; white-space: pre-wrap; line-height: 1.5; }
  .fa-cypher .kw { color: var(--accent); font-weight: 600; }

  /* Bottom query bar */
  .fa-query-cap { font-family: "Fira Code", monospace; font-size: 10px; color: var(--text-dim); letter-spacing: 0.08em; text-transform: uppercase; margin-bottom: 4px; }

  /* Widget overrides */
  .stTextInput input { background: var(--panel-2) !important; color: var(--text) !important; border: 1px solid var(--border) !important; border-radius: 4px !important; font-family: "Fira Code", monospace !important; font-size: 13px !important; }
  .stTextInput input:focus { border-color: var(--amber) !important; box-shadow: 0 0 0 2px rgba(245,158,11,0.18) !important; }
  .stSelectbox div[data-baseweb="select"] > div { background: var(--panel-2) !important; border-color: var(--border) !important; color: var(--text) !important; font-family: "Fira Code", monospace !important; font-size: 12px !important; }
  .stButton button { background: var(--amber) !important; color: #0A0E1A !important; border: 0 !important; font-family: "Fira Code", monospace !important; font-weight: 600 !important; letter-spacing: 0.06em !important; text-transform: uppercase !important; font-size: 11px !important; padding: 8px 18px !important; transition: filter 200ms ease !important; cursor: pointer !important; }
  .stButton button:hover { filter: brightness(1.1); }
  .stButton button:focus { box-shadow: 0 0 0 2px rgba(245,158,11,0.5) !important; }
  .streamlit-expanderHeader { background: var(--panel-2) !important; color: var(--text-muted) !important; font-family: "Fira Code", monospace !important; font-size: 11px !important; }

  /* Sidebar tightening */
  section[data-testid="stSidebar"] .block-container { padding-top: 1rem !important; }

  /* Empty state */
  .fa-empty { padding: 18px 12px; font-family: "Fira Code", monospace; font-size: 11px; color: var(--text-dim); text-align: center; border: 1px dashed var(--border-soft); border-radius: 4px; }

  /* Reduced motion */
  @media (prefers-reduced-motion: reduce) {
    .fa-finding, .fa-chunk, .stButton button { transition: none !important; }
  }
</style>
"""


# --------------------------------------------------------------------------- #
# Helpers                                                                     #
# --------------------------------------------------------------------------- #
def _icon(name: str) -> str:
    return ICON.get(name, "")


def _kpi(label: str, value: str, *, kind: str = "", unit: str = "") -> str:
    return (
        f'<div class="fa-kpi {kind}">'
        f'  <div class="label">{label}</div>'
        f'  <div class="value">{value}<span class="unit">{unit}</span></div>'
        f"</div>"
    )


def _section_open(icon: str, title: str, count: str = "") -> str:
    return (
        '<div class="fa-section">'
        f'  <div class="fa-section-head">{_icon(icon)}<span class="title">{title}</span>'
        f'    <span class="count">{count}</span>'
        "  </div>"
        '  <div class="fa-section-body">'
    )


def _section_close() -> str:
    return "  </div></div>"


def _cypher_highlight(cypher: str) -> str:
    keywords = (
        "MATCH", "RETURN", "WHERE", "LIMIT", "ORDER", "WITH", "AS", "OPTIONAL",
        "MERGE", "CREATE", "SET", "DELETE", "AND", "OR", "NOT",
    )
    out = cypher
    for kw in keywords:
        out = out.replace(kw, f'<span class="kw">{kw}</span>')
    return out


def _build_graph_viz(graph_facts: list[dict[str, Any]], root_ticker: str | None
                     ) -> tuple[list[Node], list[Edge]]:
    nodes: dict[str, Node] = {}
    edges: list[Edge] = []
    if not graph_facts:
        return [], []
    if root_ticker:
        nodes[root_ticker] = Node(id=root_ticker, label=root_ticker, size=30, color="#F59E0B")
    for f in graph_facts[:25]:
        if f.get("kind") == "metric":
            metric = f.get("metric") or "metric"
            value = f.get("value")
            label = f"{metric}\n{value}{' ' + str(f.get('unit')) if f.get('unit') else ''}"
            nid = f"m::{metric}::{value}"
            nodes[nid] = Node(id=nid, label=label, size=18, color="#10B981")
            if root_ticker:
                edges.append(Edge(source=root_ticker, target=nid, label=f.get("rel", "")))
        elif f.get("kind") == "relation":
            tgt = f.get("name") or "?"
            nid = f"r::{tgt}"
            nodes[nid] = Node(id=nid, label=tgt, size=18, color="#06B6D4")
            if root_ticker:
                edges.append(Edge(source=root_ticker, target=nid, label=f.get("rel", "")))
    return list(nodes.values()), edges


def _status_pills() -> str:
    settings = get_settings()
    try:
        Neo4jClient().run_cypher("RETURN 1 AS ok")
        neo_html = f'<span class="fa-pill ok">{_icon("dot")} NEO4J</span>'
    except Exception:
        neo_html = f'<span class="fa-pill down">{_icon("dot")} NEO4J</span>'
    return (
        f'{neo_html}'
        f'<span class="fa-pill">{_icon("database")} {settings.qdrant_collection}</span>'
        f'<span class="fa-pill">{_icon("code")} {settings.openai_model}</span>'
    )


# --------------------------------------------------------------------------- #
# Render                                                                       #
# --------------------------------------------------------------------------- #
def render() -> None:
    st.set_page_config(
        page_title="FinAgent · Terminal",
        page_icon="◆",
        layout="wide",
        initial_sidebar_state="collapsed",
    )
    st.markdown(CSS, unsafe_allow_html=True)

    settings = get_settings()

    # ---- Header strip ----------------------------------------------------- #
    st.markdown(
        f'<div class="fa-header">'
        f'  <div class="fa-brand">{_icon("terminal")}'
        f'    <span class="accent">FIN</span><span>AGENT</span>'
        f'    <span class="pipe">/</span><span>ANALYST TERMINAL</span>'
        f'    <span class="pipe">·</span><span style="color:var(--text-dim)">v0.1</span>'
        f'  </div>'
        f'  <div class="fa-meta">{_status_pills()}</div>'
        f"</div>",
        unsafe_allow_html=True,
    )

    # ---- Query bar (top) -------------------------------------------------- #
    qcol1, qcol2, qcol3 = st.columns([0.6, 7, 1.4])
    with qcol1:
        ticker_options = ["ANY", *settings.ticker_list]
        ticker = st.selectbox("Filter", ticker_options, label_visibility="collapsed")
        selected_ticker = None if ticker == "ANY" else ticker
    with qcol2:
        q = st.text_input(
            "Query",
            value="Summarize Apple debt exposure and which institutions manage its liabilities.",
            label_visibility="collapsed",
            placeholder="Analyst query (e.g. 'Apple long-term debt by section')",
        )
    with qcol3:
        go = st.button("Run", use_container_width=True)

    if not (go and q.strip()):
        st.markdown(
            '<div class="fa-empty">Enter a query above and press <code>Run</code> to execute the audited analyst loop.</div>',
            unsafe_allow_html=True,
        )
        return

    # ---- Run agent -------------------------------------------------------- #
    with st.spinner("router → retrieve → generate → audit"):
        result = run_agent(q.strip(), ticker=selected_ticker)

    audit: AuditReport | None = result.get("audit")
    vector_chunks = result.get("vector_chunks", [])
    graph_facts = result.get("graph_facts", [])
    cypher_used = result.get("cypher_used", [])
    trace = result.get("trace", [])

    h_score = (audit.hallucination_score if audit else 0.0) * 100
    p_score = (audit.context_precision if audit else 0.0) * 100
    n_findings = len(audit.findings) if audit else 0
    n_verified = sum(1 for f in audit.findings if f.status == "verified") if audit else 0
    iterations = result.get("iteration", 0)

    # ---- KPI strip --------------------------------------------------------- #
    h_kind = "verified" if h_score == 0 else "discrepancy" if h_score >= 50 else "amber"
    st.markdown(
        f'<div class="fa-kpis">'
        f'{_kpi("Hallucination", f"{h_score:.1f}", kind=h_kind, unit="%")}'
        f'{_kpi("Ctx precision", f"{p_score:.1f}", kind="verified" if p_score >= 80 else "amber", unit="%")}'
        f'{_kpi("Iterations", f"{iterations}", kind="amber", unit="/2")}'
        f'{_kpi("Claims", f"{n_verified}/{n_findings}", kind="verified")}'
        f'{_kpi("Chunks", f"{len(vector_chunks)}", kind="accent")}'
        f'{_kpi("Cypher", f"{len(cypher_used)}", kind="accent")}'
        f'</div>',
        unsafe_allow_html=True,
    )

    # ---- Main grid: audit · answer+map · trace ---------------------------- #
    col_audit, col_main, col_trace = st.columns([3.2, 6.0, 2.8])

    # -- Audit -------------------------------------------------------------- #
    with col_audit:
        st.markdown(
            _section_open("shield", "AUDIT FINDINGS",
                          f"{n_verified}/{n_findings} verified"),
            unsafe_allow_html=True,
        )
        if audit and audit.findings:
            for f in audit.findings:
                status = f.status
                st.markdown(
                    f'<div class="fa-finding {status}">'
                    f'  <span class="status-dot {status}">{_icon("dot")}</span>'
                    f'  <div>'
                    f'    <div class="badge {status}">{status.upper()}</div>'
                    f'    <div class="claim">{f.claim.text}</div>'
                    + (f'    <div class="note">{f.note}</div>' if f.note else "")
                    + '  </div>'
                    + "</div>",
                    unsafe_allow_html=True,
                )
        else:
            st.markdown(
                '<div class="fa-empty">No audited claims for this query.</div>',
                unsafe_allow_html=True,
            )
        st.markdown(_section_close(), unsafe_allow_html=True)

    # -- Main: answer + knowledge map -------------------------------------- #
    with col_main:
        st.markdown(
            f'<div class="fa-section-head" style="border:1px solid var(--border-soft); border-bottom:0; border-top-left-radius:6px; border-top-right-radius:6px;">'
            f'{_icon("activity")}<span class="title">ANALYST RESPONSE</span>'
            f'<span class="count">ticker: {result.get("ticker") or "auto"}</span>'
            f"</div>",
            unsafe_allow_html=True,
        )
        answer = result.get("final_answer") or "_no answer produced_"
        st.markdown(f'<div class="fa-answer">{answer}</div>', unsafe_allow_html=True)

        st.markdown(
            _section_open("graph", "KNOWLEDGE MAP", f"{len(graph_facts)} facts"),
            unsafe_allow_html=True,
        )
        nodes, edges = _build_graph_viz(graph_facts, result.get("ticker"))
        if nodes:
            agraph(
                nodes=nodes,
                edges=edges,
                config=Config(
                    width=900, height=360, directed=True,
                    physics=True, nodeHighlightBehavior=True,
                    node={"labelProperty": "label", "renderLabel": True},
                ),
            )
        else:
            st.markdown(
                '<div class="fa-empty">No graph facts retrieved for this ticker.</div>',
                unsafe_allow_html=True,
            )
        st.markdown(_section_close(), unsafe_allow_html=True)

        st.markdown(
            _section_open("file", "SOURCE ATTRIBUTIONS", f"{len(vector_chunks)} chunks"),
            unsafe_allow_html=True,
        )
        if vector_chunks:
            for c in vector_chunks[:8]:
                short_cid = c["chunk_id"].split("::")[-1] if "::" in c["chunk_id"] else c["chunk_id"][-12:]
                score = f"{c.get('score', 0):.3f}"
                st.markdown(
                    f'<div class="fa-chunk">'
                    f'  <div class="meta">'
                    f'    <span class="ticker">{c["ticker"]}</span>'
                    f'    <span class="section">{c["section"]}</span>'
                    f'    <span class="page">p.{c["page"]}</span>'
                    f'    <span class="score">{score}</span>'
                    f'    <span class="cid">#{short_cid}</span>'
                    f'  </div>'
                    f'  <div class="text">{c["text"][:300]}…</div>'
                    f"</div>",
                    unsafe_allow_html=True,
                )
        else:
            st.markdown('<div class="fa-empty">No chunks retrieved.</div>',
                        unsafe_allow_html=True)
        st.markdown(_section_close(), unsafe_allow_html=True)

    # -- Trace + cypher ----------------------------------------------------- #
    with col_trace:
        st.markdown(
            _section_open("activity", "EXECUTION TRACE", f"{len(trace)} steps"),
            unsafe_allow_html=True,
        )
        if trace:
            steps_html = "".join(
                f'<div class="step"><span class="marker">▸</span>{line}</div>'
                for line in trace
            )
            st.markdown(f'<div class="fa-trace">{steps_html}</div>', unsafe_allow_html=True)
        else:
            st.markdown('<div class="fa-empty">No trace recorded.</div>',
                        unsafe_allow_html=True)
        st.markdown(_section_close(), unsafe_allow_html=True)

        st.markdown(
            _section_open("code", "CYPHER QUERIES", f"{len(cypher_used)}"),
            unsafe_allow_html=True,
        )
        if cypher_used:
            for c in cypher_used:
                st.markdown(
                    f'<div class="fa-cypher">{_cypher_highlight(c)}</div>',
                    unsafe_allow_html=True,
                )
        else:
            st.markdown('<div class="fa-empty">No Cypher executed.</div>',
                        unsafe_allow_html=True)
        st.markdown(_section_close(), unsafe_allow_html=True)


render()
