"""
agents/travel/graph.py
───────────────────────
LangGraph StateGraph for the Travel Desk Agent.

Node execution order:
  intake → eligibility_check → budget_check →
  [budget_override_request → ⏸hr_override → ⏸admin_override →] (if exceeded)
  fetch_online_price → send_rfq → collect_quotes →
  generate_comparison → send_to_management →
  ⏸management_decision → confirm_booking → update_register → END

Human interrupt points (⏸):
  1. hr_override         — HR provides budget-overage justification
  2. admin_override      — Admin approves/rejects the HR justification
  3. management_decision — Management selects vendor (online / agency / reject)

Resume via:
  POST /agents/approvals/{id}/decide
  → updates human_approvals table
  → calls graph.invoke(Command(resume={...}), config)
"""
from __future__ import annotations

import os
from datetime import datetime
from typing import Literal

from langgraph.graph import StateGraph, START, END
from langgraph.types import interrupt

from .state import TravelState
from .nodes import (
    node_intake,
    node_eligibility_check,
    node_budget_check,
    node_budget_override_request,
    node_fetch_online_price,
    node_send_rfq,
    node_collect_quotes,
    node_generate_comparison,
    node_send_to_management,
    node_confirm_booking,
    node_update_register,
)

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://postgres:Lof%40123@localhost:5432/lof_internal",
)


# ── Shared log helper (mirrors nodes.py) ─────────────────────────────────────

def _log(state: TravelState, msg: str) -> list:
    messages = list(state.get("messages") or [])
    messages.append({"ts": datetime.utcnow().isoformat(), "msg": msg})
    return messages


# ── Human-in-loop interrupt nodes ─────────────────────────────────────────────

def node_hr_override(state: TravelState) -> TravelState:
    """
    ⏸ INTERRUPT — HR provides justification for budget overage.

    Graph pauses here; resumes when the Portal POSTs to:
      /agents/approvals/{override_approval_id}/decide
    with payload: {"decision": "approved"|"rejected", "reason": "..."}
    """
    result = interrupt({
        "type":        "hr_override",
        "approval_id": state.get("override_approval_id"),
        "message":     "Waiting for HR to provide budget override justification.",
    })
    decision = result.get("decision", "approved")
    reason   = result.get("reason", "")
    return {
        **state,
        "current_node":    "hr_override",
        "override_reason": reason,
        "decision":        decision,
        "messages": _log(
            state,
            f"HR override: {decision}" + (f" — {reason}" if reason else ""),
        ),
    }


def node_admin_override(state: TravelState) -> TravelState:
    """
    ⏸ INTERRUPT — Admin approves or rejects the HR-justified budget override.

    Resumes when admin decides in the Portal.
    """
    result = interrupt({
        "type":        "admin_override",
        "approval_id": state.get("override_approval_id"),
        "message":     "Waiting for Admin to approve budget override.",
    })
    decision = result.get("decision", "approved")
    note     = result.get("note", "")
    return {
        **state,
        "current_node":  "admin_override",
        "decision":      decision,
        "decision_note": note,
        "messages": _log(state, f"Admin override decision: {decision}"),
    }


def node_management_decision(state: TravelState) -> TravelState:
    """
    ⏸ INTERRUPT — Management selects vendor from the comparison report.

    decision values: 'online' | '<agency_id>' | 'rejected'
    Resumes when management selects in the Portal.
    """
    result = interrupt({
        "type":        "management_decision",
        "approval_id": state.get("mgmt_approval_id"),
        "message":     "Waiting for management to select vendor.",
    })
    decision = result.get("decision", "online")
    note     = result.get("note", "")
    return {
        **state,
        "current_node":  "management_decision",
        "decision":      decision,
        "decision_note": note,
        "messages": _log(state, f"Management selected: {decision}"),
    }


# ── Routing functions ─────────────────────────────────────────────────────────

def _route_after_intake(
    state: TravelState,
) -> Literal["eligibility_check", "__end__"]:
    return "__end__" if state.get("error") else "eligibility_check"


def _route_after_budget(
    state: TravelState,
) -> Literal["budget_override_request", "fetch_online_price"]:
    return (
        "budget_override_request"
        if state.get("budget_exceeded")
        else "fetch_online_price"
    )


def _route_after_hr_override(
    state: TravelState,
) -> Literal["admin_override", "__end__"]:
    return "__end__" if state.get("decision") == "rejected" else "admin_override"


def _route_after_admin_override(
    state: TravelState,
) -> Literal["fetch_online_price", "__end__"]:
    return (
        "__end__" if state.get("decision") == "rejected" else "fetch_online_price"
    )


def _route_after_management(
    state: TravelState,
) -> Literal["confirm_booking", "__end__"]:
    return "__end__" if state.get("decision") == "rejected" else "confirm_booking"


# ── Checkpointer setup ────────────────────────────────────────────────────────

def _make_checkpointer():
    """
    Try PostgreSQL checkpointer (requires psycopg v3 + psycopg-pool).
    Falls back to MemorySaver (in-process, lost on restart) in dev.

    autocommit=True is required because PostgresSaver.setup() runs
    CREATE INDEX CONCURRENTLY which cannot execute inside a transaction.
    """
    try:
        from psycopg_pool import ConnectionPool
        from langgraph.checkpoint.postgres import PostgresSaver

        pool = ConnectionPool(
            conninfo=DATABASE_URL,
            max_size=10,
            open=False,
            kwargs={"autocommit": True, "prepare_threshold": 0},
        )
        pool.open(wait=True, timeout=5)
        saver = PostgresSaver(pool)
        saver.setup()
        print("[travel_graph] PostgreSQL checkpointer active.")
        return saver
    except Exception as exc:
        print(
            f"[travel_graph] PostgreSQL checkpointer unavailable ({exc}). "
            "Falling back to MemorySaver — state will not persist across restarts."
        )
        from langgraph.checkpoint.memory import MemorySaver
        return MemorySaver()


# ── Graph factory ─────────────────────────────────────────────────────────────

def build_travel_graph(checkpointer=None):
    """Build and compile the Travel Desk StateGraph."""
    cp = checkpointer if checkpointer is not None else _make_checkpointer()

    workflow = StateGraph(TravelState)

    # ── Nodes ──────────────────────────────────────────────────────────────────
    workflow.add_node("intake",                  node_intake)
    workflow.add_node("eligibility_check",        node_eligibility_check)
    workflow.add_node("budget_check",             node_budget_check)
    workflow.add_node("budget_override_request",  node_budget_override_request)
    workflow.add_node("hr_override",              node_hr_override)
    workflow.add_node("admin_override",           node_admin_override)
    workflow.add_node("fetch_online_price",       node_fetch_online_price)
    workflow.add_node("send_rfq",                 node_send_rfq)
    workflow.add_node("collect_quotes",           node_collect_quotes)
    workflow.add_node("generate_comparison",      node_generate_comparison)
    workflow.add_node("send_to_management",       node_send_to_management)
    workflow.add_node("management_decision",      node_management_decision)
    workflow.add_node("confirm_booking",          node_confirm_booking)
    workflow.add_node("update_register",          node_update_register)

    # ── Edges ──────────────────────────────────────────────────────────────────
    workflow.add_edge(START, "intake")

    # Intake validation: fail fast if required fields missing
    workflow.add_conditional_edges(
        "intake", _route_after_intake,
        {"eligibility_check": "eligibility_check", "__end__": END},
    )

    workflow.add_edge("eligibility_check", "budget_check")

    # Budget gate: within limit → fetch prices; exceeded → two-stage override
    workflow.add_conditional_edges(
        "budget_check", _route_after_budget,
        {
            "budget_override_request": "budget_override_request",
            "fetch_online_price":      "fetch_online_price",
        },
    )

    # Override path: notify HR → HR interrupt → Admin interrupt → prices
    workflow.add_edge("budget_override_request", "hr_override")
    workflow.add_conditional_edges(
        "hr_override", _route_after_hr_override,
        {"admin_override": "admin_override", "__end__": END},
    )
    workflow.add_conditional_edges(
        "admin_override", _route_after_admin_override,
        {"fetch_online_price": "fetch_online_price", "__end__": END},
    )

    # Price fetching: online price first, then fire-off agency RFQs
    workflow.add_edge("fetch_online_price", "send_rfq")
    workflow.add_edge("send_rfq",           "collect_quotes")

    # Report pipeline
    workflow.add_edge("collect_quotes",      "generate_comparison")
    workflow.add_edge("generate_comparison", "send_to_management")
    workflow.add_edge("send_to_management",  "management_decision")

    # Vendor selection interrupt
    workflow.add_conditional_edges(
        "management_decision", _route_after_management,
        {"confirm_booking": "confirm_booking", "__end__": END},
    )

    # Booking completion
    workflow.add_edge("confirm_booking",  "update_register")
    workflow.add_edge("update_register",  END)

    return workflow.compile(checkpointer=cp)


# ── Module-level singleton ────────────────────────────────────────────────────
# One compiled graph reused across all API requests.
# thread_id (= run_id) isolates each travel request's checkpoint.
travel_graph = build_travel_graph()
