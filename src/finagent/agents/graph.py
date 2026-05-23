"""Compile the LangGraph state machine."""
from __future__ import annotations

from langgraph.graph import END, StateGraph

from finagent.agents.nodes import (
    audit_node,
    finalize_node,
    generate_node,
    needs_correction,
    retrieve_node,
    router_node,
)
from finagent.agents.state import AgentState


def build_agent():
    g = StateGraph(AgentState)

    g.add_node("router", router_node)
    g.add_node("retrieve", retrieve_node)
    g.add_node("generate", generate_node)
    g.add_node("audit", audit_node)
    g.add_node("finalize", finalize_node)

    g.set_entry_point("router")
    g.add_edge("router", "retrieve")
    g.add_edge("retrieve", "generate")
    g.add_edge("generate", "audit")
    g.add_conditional_edges(
        "audit",
        needs_correction,
        {"correct": "generate", "finalize": "finalize"},
    )
    g.add_edge("finalize", END)
    return g.compile()


def run(question: str, ticker: str | None = None) -> AgentState:
    agent = build_agent()
    initial: AgentState = {"question": question, "ticker": ticker, "trace": []}
    return agent.invoke(initial)
