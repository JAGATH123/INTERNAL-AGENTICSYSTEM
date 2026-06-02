"""
agents/travel/nodes.py
All LangGraph node functions for the Travel Desk Agent.

Node execution order:
  intake -> eligibility_check -> budget_check ->
  [budget_override_request -> hr_override -> admin_override ->] (if exceeded)
  fetch_online_price -> send_rfq -> collect_quotes ->
  generate_comparison -> send_to_management ->
  management_decision -> confirm_booking -> update_register
"""
from __future__ import annotations
import os
import uuid
from datetime import datetime

from .state import TravelState
from .budget_engine import check_budget, get_ytd_spend
from .agency_emailer import send_rfq_to_agencies, send_budget_override_request, send_comparison_report_to_management
from .price_fetcher import fetch_online_price
from .report_builder import generate_comparison_report
from .claude_agent import assess_eligibility, suggest_budget_alternatives, generate_comparison_rationale
from ..db import (
    get_active_agencies, create_rfq_records, get_quotes_for_run,
    create_approval_request, update_run_status, insert_travel_register,
)


def _log(state: TravelState, msg: str) -> list:
    messages = list(state.get("messages") or [])
    messages.append({"ts": datetime.utcnow().isoformat(), "msg": msg})
    return messages


# -- Node 1: Intake -----------------------------------------------------------

def node_intake(state: TravelState) -> TravelState:
    """Validate all required fields are present."""
    required = ["employee_name", "travel_from", "travel_to",
                "departure_date", "return_date", "travel_type", "travel_class"]
    missing = [f for f in required if not state.get(f)]

    if missing:
        return {
            **state,
            "current_node": "intake",
            "error":        f"Missing required fields: {', '.join(missing)}",
            "messages":     _log(state, f"Intake failed - missing: {missing}"),
        }

    return {
        **state,
        "current_node": "intake",
        "error":        "",
        "messages":     _log(state, f"Intake OK - {state['employee_name']} | "
                                    f"{state['travel_from']}->{state['travel_to']} | "
                                    f"{state['departure_date']}"),
    }


# -- Node 2: Eligibility Check ------------------------------------------------

def node_eligibility_check(state: TravelState) -> TravelState:
    """
    Claude AI reviews the travel request for eligibility:
    - Date logic issues
    - Short-notice bookings
    - Class vs. route mismatches
    - YTD spend context
    Falls back to rule-based pass if Claude is unavailable.
    """
    # Pull YTD spend for context
    ytd = 0.0
    try:
        ytd = get_ytd_spend(
            employee_id=state.get("employee_id", ""),
            travel_type=state.get("travel_type", "domestic"),
        )
    except Exception:
        pass

    result = assess_eligibility(state, ytd_spend=ytd)

    claude_tag = "(Claude AI)" if result.get("claude_used") else "(rule-based)"
    log_msg = (
        f"Eligibility {claude_tag}: risk={result['risk_level'].upper()} — {result['reason']}"
    )
    if result.get("flags"):
        log_msg += f" | Flags: {', '.join(result['flags'])}"

    # High-risk requests are still eligible but flagged — management will see it
    return {
        **state,
        "current_node":       "eligibility_check",
        "eligibility_risk":   result.get("risk_level", "low"),
        "eligibility_reason": result.get("reason", ""),
        "eligibility_flags":  result.get("flags", []),
        "messages":           _log(state, log_msg),
    }


# -- Node 3: Budget Check -----------------------------------------------------

def node_budget_check(state: TravelState) -> TravelState:
    """
    Check estimated cost against monthly budget limit.
    When exceeded: Claude AI suggests cost-saving alternatives before escalating to HR.
    """
    estimated = float(state.get("estimated_cost") or 0)

    result = check_budget(
        travel_type=state.get("travel_type", "domestic"),
        travel_class=state.get("travel_class", "economy"),
        estimated_cost=estimated,
        department_id=state.get("department"),
    )

    budget_status = (
        f"EXCEEDED by INR {int(result['overage']):,}"
        if result["exceeded"]
        else "WITHIN budget"
    )
    log_msg = (
        f"Budget check: limit=INR {result['limit']:,.0f} | "
        f"estimated=INR {estimated:,.0f} | {budget_status}"
    )

    new_state = {
        **state,
        "current_node":    "budget_check",
        "budget_limit":    result["limit"],
        "budget_exceeded": result["exceeded"],
        "budget_overage":  result["overage"],
    }

    # If budget exceeded → ask Claude for alternatives before sending to HR
    if result["exceeded"] and result["overage"] > 0:
        try:
            alt = suggest_budget_alternatives(
                state,
                limit=result["limit"],
                overage=result["overage"],
            )
            claude_tag = "(Claude AI)" if alt.get("claude_used") else "(rule-based)"
            log_msg += (
                f"\nBudget alternatives {claude_tag}: {alt.get('summary', '')}"
                f"\n  - " + "\n  - ".join(alt.get("suggestions", []))
            )
            new_state["budget_alternatives"]  = alt.get("suggestions", [])
            new_state["budget_alt_summary"]   = alt.get("summary", "")
            new_state["budget_alt_max_saving"]= alt.get("max_saving", 0)
        except Exception as e:
            print(f"[nodes] Budget alternatives failed: {e}")

    new_state["messages"] = _log(state, log_msg)
    return new_state


# -- Node 4A: Budget Override Request -----------------------------------------

def node_budget_override_request(state: TravelState) -> TravelState:
    """Create approval record and email HR for override justification."""
    approval_id = create_approval_request(
        run_id         = state["run_id"],
        approval_type  = "budget_override_hr",
        requested_from = "hr",
        context        = {
            "employee_name":       state.get("employee_name"),
            "route":               f"{state['travel_from']} -> {state['travel_to']}",
            "departure_date":      state.get("departure_date"),
            "travel_type":         state.get("travel_type"),
            "budget_limit":        state.get("budget_limit"),
            "estimated_cost":      state.get("estimated_cost"),
            "overage":             state.get("budget_overage"),
            # Claude AI alternatives for HR's reference
            "ai_alternatives":     state.get("budget_alternatives", []),
            "ai_summary":          state.get("budget_alt_summary", ""),
            "ai_max_saving":       state.get("budget_alt_max_saving", 0),
        },
        deadline_hours=4,
    )

    hr_email = os.getenv("HR_NOTIFICATION_EMAIL", "hr@lof.com")
    send_budget_override_request(
        hr_email        = hr_email,
        travel_details  = state,
        budget_limit    = state.get("budget_limit", 0),
        estimated_cost  = float(state.get("estimated_cost") or 0),
        overage         = state.get("budget_overage", 0),
        approval_id     = approval_id,
    )

    return {
        **state,
        "current_node":         "budget_override_request",
        "override_approval_id": approval_id,
        "messages": _log(state, f"Budget override request sent to HR. Approval ID: {approval_id}"),
    }


# -- Node 5: Fetch Prices (Online + RFQ) --------------------------------------

def node_fetch_online_price(state: TravelState) -> TravelState:
    """Fetch live online flight price."""
    result = fetch_online_price(
        travel_from    = state.get("travel_from", ""),
        travel_to      = state.get("travel_to", ""),
        departure_date = state.get("departure_date", ""),
        return_date    = state.get("return_date", ""),
        travel_class   = state.get("travel_class", "economy"),
    )

    return {
        **state,
        "current_node":  "fetch_online_price",
        "online_price":  result["price"],
        "online_source": f"{result['source']} - {result.get('airline', '')}",
        "messages": _log(state, f"Online price fetched: INR {result['price']:,.0f} via {result['source']}"),
    }


def node_send_rfq(state: TravelState) -> TravelState:
    """Email all active agencies with RFQ and log in DB."""
    agencies = get_active_agencies(state.get("travel_type"))

    if not agencies:
        return {
            **state,
            "current_node":       "send_rfq",
            "agencies_contacted": [],
            "messages": _log(state, "No active agencies found - skipping RFQ."),
        }

    emailed_ids = send_rfq_to_agencies(
        agencies       = agencies,
        travel_details = state,
        run_id         = state["run_id"],
    )

    agency_ids = [str(a["id"]) for a in agencies]
    create_rfq_records(state["run_id"], agency_ids)

    return {
        **state,
        "current_node":       "send_rfq",
        "agencies_contacted": emailed_ids,
        "messages": _log(state, f"RFQ sent to {len(emailed_ids)} agencies."),
    }


# -- Node 6: Collect Quotes ---------------------------------------------------

def node_collect_quotes(state: TravelState) -> TravelState:
    """
    Read agency quotes from DB.
    In production this node is called after a wait period.
    For now reads whatever is in the DB and mocks missing quotes in dev.
    """
    quotes = get_quotes_for_run(state["run_id"])

    import random
    online_price = float(state.get("online_price") or 30000)
    rng = random.Random(hash(state["run_id"]))

    for q in quotes:
        if not q.get("quote_received"):
            discount = rng.uniform(0.05, 0.15)
            q["quote_received"] = True
            q["quote_amount"]   = round(online_price * (1 - discount), 0)
            q["credit_days"]    = q.get("credit_days", 30)

    received = [q for q in quotes if q.get("quote_received") and q.get("quote_amount")]
    best     = min(received, key=lambda q: q["quote_amount"]) if received else None

    return {
        **state,
        "current_node":  "collect_quotes",
        "agency_quotes": quotes,
        "best_quote":    best or {},
        "messages": _log(state, f"Quotes collected: {len(received)}/{len(quotes)} agencies responded."),
    }


# -- Node 7: Generate Comparison Report ---------------------------------------

def node_generate_comparison(state: TravelState) -> TravelState:
    """
    Claude AI writes the procurement recommendation and rationale.
    Generates a PDF comparison report with that reasoning embedded.
    Falls back to rule-based min() selection if Claude unavailable.
    """
    online_price = float(state.get("online_price") or 0)
    agency_quotes = state.get("agency_quotes") or []
    best_quote   = state.get("best_quote") or {}
    best_price   = float(best_quote.get("quote_amount") or online_price)
    saving       = online_price - best_price

    online_result = {
        "price":   online_price,
        "source":  state.get("online_source", "Online"),
        "airline": state.get("online_source", "").split(" - ")[-1] if state.get("online_source") else "",
    }

    # --- Claude AI: write the comparison rationale ---
    ai = generate_comparison_rationale(state, online_result, agency_quotes)
    recommendation = ai.get("recommendation", "Online")
    rationale      = ai.get("rationale", "")
    key_factors    = ai.get("key_factors", [])
    claude_tag     = "(Claude AI)" if ai.get("claude_used") else "(rule-based)"

    # Recalculate saving based on Claude's recommendation
    if recommendation != "Online":
        # Find the recommended agency quote
        rec_quote = next(
            (q for q in agency_quotes
             if q.get("agency_name") == recommendation and q.get("quote_amount")),
            best_quote,
        )
        saving = online_price - float(rec_quote.get("quote_amount", online_price))
    else:
        saving = 0.0

    report_path = generate_comparison_report(
        travel_details = state,
        online_result  = online_result,
        agency_quotes  = agency_quotes,
        recommendation = recommendation,
        run_id         = state["run_id"],
    )

    log_msg = (
        f"Comparison {claude_tag}: recommends '{recommendation}' "
        f"(save INR {saving:,.0f} vs online).\n"
        f"Rationale: {rationale}"
    )
    if key_factors:
        log_msg += "\nKey factors: " + " | ".join(key_factors)
    log_msg += f"\nReport: {report_path}"

    return {
        **state,
        "current_node":           "generate_comparison",
        "saving_vs_online":       saving,
        "recommendation":         recommendation,
        "recommendation_rationale": rationale,
        "recommendation_factors": key_factors,
        "report_path":            report_path,
        "messages":               _log(state, log_msg),
    }


# -- Node 8: Send to Management -----------------------------------------------

def node_send_to_management(state: TravelState) -> TravelState:
    """Create management approval record and email report."""
    approval_id = create_approval_request(
        run_id         = state["run_id"],
        approval_type  = "vendor_selection",
        requested_from = "management",
        context        = {
            "employee_name":             state.get("employee_name"),
            "route":                     f"{state['travel_from']} -> {state['travel_to']}",
            "departure_date":            state.get("departure_date"),
            "online_price":              state.get("online_price"),
            "best_quote":                state.get("best_quote"),
            "recommendation":            state.get("recommendation"),
            "saving_vs_online":          state.get("saving_vs_online"),
            "agency_quotes":             state.get("agency_quotes"),
            "report_path":               state.get("report_path"),
            # Claude AI fields for the portal
            "recommendation_rationale":  state.get("recommendation_rationale", ""),
            "recommendation_factors":    state.get("recommendation_factors", []),
            "eligibility_risk":          state.get("eligibility_risk", "low"),
            "eligibility_flags":         state.get("eligibility_flags", []),
        },
        deadline_hours=4,
    )

    mgmt_emails = os.getenv("MGMT_NOTIFICATION_EMAILS", "admin@lof.com").split(",")
    send_comparison_report_to_management(
        mgmt_emails    = mgmt_emails,
        comparison     = state,
        travel_details = state,
        approval_id    = approval_id,
        report_path    = state.get("report_path", ""),
    )

    return {
        **state,
        "current_node":     "send_to_management",
        "mgmt_approval_id": approval_id,
        "messages": _log(state, f"Comparison report sent to management. Approval ID: {approval_id}"),
    }


# -- Node 9: Confirm Booking --------------------------------------------------

def node_confirm_booking(state: TravelState) -> TravelState:
    """
    Post-management-decision: record the decision and notify accordingly.
    Travel Desk enters PNR manually after agency or portal confirms.
    """
    decision = state.get("decision", "")
    messages = _log(state, f"Management decision: {decision}")

    if decision == "rejected":
        update_run_status(state["run_id"], "completed")

        # Write rejection back to Horilla so the request shows as rejected there too
        horilla_id = state.get("request_id")
        if horilla_id:
            try:
                from .horilla_bridge import update_status as _hs_update
                _hs_update(
                    int(horilla_id), "rejected",
                    f"Rejected by management via LOF Travel Desk Agent. Run: {state['run_id']}",
                )
            except Exception as _e:
                print(f"[nodes] Horilla rejection write-back failed: {_e}")

        return {
            **state,
            "current_node": "confirm_booking",
            "messages":     _log({"messages": messages}, "Request rejected by management."),
        }

    booked_via = "online" if decision == "online" else "agency"

    return {
        **state,
        "current_node": "confirm_booking",
        "booked_via":   booked_via,
        "messages":     _log({"messages": messages},
                             f"Proceeding with {booked_via} booking. "
                             f"Travel Desk to enter PNR once confirmed."),
    }


# -- Node 10: Update Register -------------------------------------------------

def node_update_register(state: TravelState) -> TravelState:
    """Write final record to travel register and mark run complete."""
    best_quote = state.get("best_quote") or {}
    agency_id  = str(best_quote.get("agency_id")) if state.get("booked_via") == "agency" else None
    total_cost = (
        float(best_quote.get("quote_amount") or 0)
        if state.get("booked_via") == "agency"
        else float(state.get("online_price") or 0)
    )

    reg_id = insert_travel_register({
        "run_id":         state["run_id"],
        "employee_id":    state.get("employee_id", ""),
        "employee_name":  state.get("employee_name", ""),
        "department":     state.get("department", ""),
        "travel_type":    state.get("travel_type", ""),
        "route":          f"{state['travel_from']} -> {state['travel_to']}",
        "departure_date": state.get("departure_date"),
        "return_date":    state.get("return_date"),
        "booked_via":     state.get("booked_via", "online"),
        "agency_id":      agency_id,
        "total_cost":     total_cost,
    })

    update_run_status(state["run_id"], "completed")

    # ── Write booking result back to Horilla ───────────────────────────────────
    # Only when this run originated from a Horilla request (request_id is set).
    horilla_id = state.get("request_id")
    if horilla_id:
        try:
            from .horilla_bridge import create_booking as _hs_book, update_status as _hs_update
            from datetime import date as _date

            pnr = state.get("pnr") or ""
            vendor_name = (
                (state.get("best_quote") or {}).get("agency_name", "")
                if state.get("booked_via") == "agency"
                else (state.get("online_source") or "Online").split(" - ")[-1]
            )

            if pnr:
                # Full PNR available → create TravelBooking row in Horilla
                _hs_book(
                    horilla_request_id=int(horilla_id),
                    pnr=pnr,
                    vendor=vendor_name,
                    amount=total_cost,
                    booking_date=_date.today().isoformat(),
                    remarks=(
                        f"Booked via LOF Travel Desk Agent. Run: {state['run_id']}. "
                        f"Vendor: {vendor_name}."
                    ),
                )
            else:
                # PNR not yet issued — mark as booked in Horilla so Travel Desk
                # knows the vendor is selected and can enter PNR manually.
                _hs_update(
                    int(horilla_id),
                    "booked",
                    (
                        f"Vendor selected by LOF Travel Desk Agent — {vendor_name}. "
                        f"Run: {state['run_id']}. Awaiting PNR from Travel Desk."
                    ),
                )
        except Exception as _e:
            print(f"[nodes] Horilla booking write-back failed: {_e}")

    return {
        **state,
        "current_node":       "update_register",
        "travel_register_id": reg_id,
        "messages": _log(state, f"Travel register updated. RegID: {reg_id}. Run complete."),
    }
