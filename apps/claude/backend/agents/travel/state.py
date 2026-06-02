"""
agents/travel/state.py
──────────────────────
TypedDict that represents the full state of a travel desk agent run.
LangGraph checkpoints this at every node transition.
"""
from __future__ import annotations
from typing import TypedDict, Any


class TravelState(TypedDict, total=False):
    # ── Identity ──────────────────────────────────────────────────────────────
    run_id:           str
    request_id:       str           # Horilla TravelRequest PK
    triggered_by:     str           # platform user_id who started the run

    # ── Request data (from Horilla) ───────────────────────────────────────────
    employee_id:      str
    employee_name:    str
    department:       str
    travel_type:      str           # domestic | international
    travel_class:     str           # economy | business | first
    travel_from:      str
    travel_to:        str
    departure_date:   str           # ISO date string
    return_date:      str
    purpose:          str
    estimated_cost:   float
    pax:              int           # number of passengers (default 1)

    # ── Eligibility check (Claude AI) ─────────────────────────────────────────
    eligibility_risk:   str           # low | medium | high
    eligibility_reason: str           # Claude's one-line assessment
    eligibility_flags:  list[str]     # specific flags raised

    # ── Budget check ──────────────────────────────────────────────────────────
    budget_limit:     float
    budget_exceeded:  bool
    budget_overage:   float
    override_reason:  str           # HR fills this when budget exceeded
    override_approval_id: str       # UUID of human_approvals row
    # Claude AI alternatives when budget exceeded:
    budget_alternatives:   list[str]
    budget_alt_summary:    str
    budget_alt_max_saving: float

    # ── Agency RFQ ────────────────────────────────────────────────────────────
    agencies_contacted: list[str]   # list of agency UUIDs
    rfq_deadline:       str         # ISO datetime

    # ── Price comparison ──────────────────────────────────────────────────────
    online_price:       float
    online_source:      str
    agency_quotes:      list[dict]  # [{agency_id, agency_name, amount, credit_days}]
    best_quote:         dict        # cheapest agency quote
    saving_vs_online:            float
    recommendation:              str        # 'online' | agency_name
    recommendation_rationale:    str        # Claude's reasoning text
    recommendation_factors:      list[str]  # Claude's key decision factors
    report_path:                 str        # path to generated PDF

    # ── Management decision ───────────────────────────────────────────────────
    mgmt_approval_id:   str
    decision:           str         # 'online' | agency_id | 'rejected'
    decision_note:      str

    # ── Booking outcome ───────────────────────────────────────────────────────
    pnr:                str
    ticket_cost:        float
    booked_via:         str         # 'online' | 'agency'
    travel_register_id: str

    # ── Control flow ──────────────────────────────────────────────────────────
    current_node:       str
    error:              str
    messages:           list[dict]  # log of all agent actions for audit
