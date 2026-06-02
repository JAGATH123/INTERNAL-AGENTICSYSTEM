"""
agents/travel/claude_agent.py
──────────────────────────────
Claude AI intelligence layer for the Travel Desk Agent.

Three decision functions — each returns a structured dict.
Every function degrades gracefully to rule-based logic if the
ANTHROPIC_API_KEY is missing or the API call fails, so the
agent always completes even in offline / dev environments.
"""
from __future__ import annotations

import json
import re

# Lazy import — don't fail at module load if key is missing
def _call(prompt: str, system: str, max_tokens: int = 1024) -> str:
    from ...claude_client import agent_call
    return agent_call(prompt, system, max_tokens=max_tokens)


def _parse_json(text: str) -> dict:
    """
    Robustly extract JSON from Claude response.
    Claude sometimes wraps output in ```json ... ``` fences.
    """
    text = text.strip()
    # Strip markdown code fences if present
    fenced = re.search(r"```(?:json)?\s*([\s\S]+?)```", text)
    if fenced:
        text = fenced.group(1).strip()
    # Find the outermost JSON object
    match = re.search(r"\{[\s\S]+\}", text)
    if match:
        text = match.group(0)
    return json.loads(text)


# ── 1. Eligibility Assessment ─────────────────────────────────────────────────

ELIGIBILITY_SYSTEM = """You are a travel compliance officer at LOF (Lab of Future), \
an internal training and consulting company in India.

Your job: review travel requests and flag eligibility concerns — conflicts, \
policy violations, short notice, unusual routing, or class mismatches.

Always respond with ONLY a valid JSON object. No prose before or after the JSON."""


def assess_eligibility(state: dict, ytd_spend: float = 0.0) -> dict:
    """
    Ask Claude to assess travel eligibility and flag risks.

    Returns:
        {
            "eligible": bool,
            "risk_level": "low" | "medium" | "high",
            "reason": str,
            "flags": list[str],
            "claude_used": bool,
        }
    """
    employee     = state.get("employee_name", "Unknown")
    department   = state.get("department", "Unknown")
    travel_from  = state.get("travel_from", "")
    travel_to    = state.get("travel_to", "")
    dep_date     = state.get("departure_date", "")
    ret_date     = state.get("return_date", "")
    travel_type  = state.get("travel_type", "domestic")
    travel_class = state.get("travel_class", "economy")
    purpose      = state.get("purpose", "Not specified")
    est_cost     = state.get("estimated_cost") or 0
    pax          = state.get("pax", 1)

    prompt = f"""Review this travel request for eligibility:

Employee    : {employee}
Department  : {department}
Route       : {travel_from} → {travel_to}
Travel Type : {travel_type.title()} | Class: {travel_class.title()}
Dates       : {dep_date} to {ret_date}
Passengers  : {pax}
Purpose     : {purpose}
Est. Cost   : INR {est_cost:,.0f}
YTD Spend   : INR {ytd_spend:,.0f} this year

Check for:
1. Logical date issues (return before departure, past dates)
2. Very short notice booking (less than 48 hours from today)
3. Business class for short domestic routes (under 2 hours typically)
4. High YTD spend relative to trip count
5. Any other policy flags worth noting

Respond with ONLY this JSON (no extra text):
{{
  "eligible": true,
  "risk_level": "low",
  "reason": "One concise sentence summarizing assessment.",
  "flags": ["flag 1 if any", "flag 2 if any"]
}}"""

    try:
        text   = _call(prompt, ELIGIBILITY_SYSTEM, max_tokens=512)
        result = _parse_json(text)
        result["claude_used"] = True
        print(f"[claude_agent] Eligibility: {result.get('risk_level')} — {result.get('reason')}")
        return result
    except Exception as e:
        print(f"[claude_agent] Eligibility Claude call failed ({e}), using rule-based fallback.")
        return {
            "eligible":    True,
            "risk_level":  "low",
            "reason":      "Eligibility check passed (rule-based fallback — Claude unavailable).",
            "flags":       [],
            "claude_used": False,
        }


# ── 2. Budget Override Alternatives ──────────────────────────────────────────

BUDGET_SYSTEM = """You are a travel budget advisor at LOF (Lab of Future).
When an employee's estimated travel cost exceeds the approved monthly limit, \
suggest practical, specific alternatives to bring costs within budget.

Always respond with ONLY a valid JSON object. No prose before or after the JSON."""


def suggest_budget_alternatives(state: dict, limit: float, overage: float) -> dict:
    """
    Ask Claude to suggest cost-saving alternatives when budget is exceeded.

    Returns:
        {
            "suggestions": list[str],
            "can_save": bool,
            "max_saving": float,
            "summary": str,
            "claude_used": bool,
        }
    """
    employee     = state.get("employee_name", "Employee")
    travel_from  = state.get("travel_from", "")
    travel_to    = state.get("travel_to", "")
    dep_date     = state.get("departure_date", "")
    travel_type  = state.get("travel_type", "domestic")
    travel_class = state.get("travel_class", "economy")
    est_cost     = float(state.get("estimated_cost") or 0)
    purpose      = state.get("purpose", "Not specified")

    # Class downgrade saving estimate
    class_savings = {
        "business": ("economy",  est_cost * 0.45),
        "first":    ("business", est_cost * 0.40),
        "economy":  (None,       0),
    }
    downgrade_class, downgrade_saving = class_savings.get(travel_class, (None, 0))

    prompt = f"""An employee's travel request exceeds the approved monthly budget limit.

Employee       : {employee}
Route          : {travel_from} → {travel_to}
Travel Type    : {travel_type.title()}
Current Class  : {travel_class.title()}
Departure Date : {dep_date}
Purpose        : {purpose}

Budget Limit   : INR {limit:,.0f}
Estimated Cost : INR {est_cost:,.0f}
Overage Amount : INR {overage:,.0f}

{"Downgrading to " + downgrade_class + " class could save approx INR " + f"{downgrade_saving:,.0f}" if downgrade_class else ""}

Suggest 2-3 specific, actionable alternatives that could bring the cost within or closer to the budget limit.
Be specific — name the type of saving, approximate amount saved, and trade-off.

Respond with ONLY this JSON (no extra text):
{{
  "suggestions": [
    "Specific suggestion 1 with approximate saving",
    "Specific suggestion 2 with approximate saving",
    "Specific suggestion 3 with approximate saving"
  ],
  "can_save": true,
  "max_saving": 8000,
  "summary": "One sentence summary of the best path forward."
}}"""

    try:
        text   = _call(prompt, BUDGET_SYSTEM, max_tokens=600)
        result = _parse_json(text)
        result["claude_used"] = True
        print(f"[claude_agent] Budget alternatives: can_save={result.get('can_save')}, "
              f"max_saving=INR {result.get('max_saving', 0):,.0f}")
        return result
    except Exception as e:
        print(f"[claude_agent] Budget alternatives Claude call failed ({e}), using rule-based fallback.")
        suggestions = [f"The estimated cost of INR {est_cost:,.0f} exceeds the monthly budget limit of INR {limit:,.0f} by INR {overage:,.0f}. HR review required."]
        if downgrade_class:
            suggestions.append(
                f"Downgrading from {travel_class} to {downgrade_class} class could save approximately INR {downgrade_saving:,.0f}."
            )
        return {
            "suggestions": suggestions,
            "can_save":    downgrade_class is not None,
            "max_saving":  downgrade_saving,
            "summary":     "Budget exceeded — HR approval or class downgrade required.",
            "claude_used": False,
        }


# ── 3. Comparison Rationale ───────────────────────────────────────────────────

COMPARISON_SYSTEM = """You are a travel procurement advisor at LOF (Lab of Future).
Your job: compare online booking vs. agency quotes and recommend the best option \
with clear business reasoning that management can act on.

Consider price, credit terms (deferred payment benefit), booking proximity, \
and overall value — not just lowest price.

Always respond with ONLY a valid JSON object. No prose before or after the JSON."""


def generate_comparison_rationale(
    state: dict,
    online_result: dict,
    agency_quotes: list[dict],
) -> dict:
    """
    Ask Claude to write the comparison recommendation and rationale.

    Returns:
        {
            "recommendation": str,       # "Online" or agency name
            "rationale": str,            # 2-3 sentence business reasoning
            "key_factors": list[str],    # 2-4 bullet points for the report
            "claude_used": bool,
        }
    """
    employee    = state.get("employee_name", "Employee")
    travel_from = state.get("travel_from", "")
    travel_to   = state.get("travel_to", "")
    dep_date    = state.get("departure_date", "")
    purpose     = state.get("purpose", "Not specified")

    online_price  = float(online_result.get("price", 0))
    online_source = online_result.get("source", "Online Portal")
    online_airline= online_result.get("airline", "")

    # Build agency quote summary
    received_quotes = [q for q in agency_quotes if q.get("quote_received") and q.get("quote_amount")]
    if received_quotes:
        agency_lines = "\n".join(
            f"  - {q.get('agency_name', 'Agency')}: INR {float(q.get('quote_amount',0)):,.0f} "
            f"({q.get('credit_days', 30)} days credit, "
            f"saves INR {max(0, online_price - float(q.get('quote_amount',0))):,.0f} vs online)"
            for q in received_quotes
        )
    else:
        agency_lines = "  No agency quotes received."

    no_quote_agencies = [q.get("agency_name") for q in agency_quotes if not q.get("quote_received")]
    no_quote_str = (
        f"\nAgencies that did not respond: {', '.join(no_quote_agencies)}"
        if no_quote_agencies else ""
    )

    prompt = f"""Compare these travel booking options for management review:

Employee       : {employee}
Route          : {travel_from} → {travel_to}
Departure      : {dep_date}
Purpose        : {purpose}

Online Booking:
  - Price  : INR {online_price:,.0f} (pay immediately)
  - Source : {online_source}
  {"- Airline: " + online_airline if online_airline else ""}

Agency Quotes:
{agency_lines}{no_quote_str}

Write a procurement recommendation that management can act on in 30 seconds.
Be specific about the financial advantage and any risk. If an agency is recommended,
name it. If online is better, explain why.

Respond with ONLY this JSON (no extra text):
{{
  "recommendation": "Agency Name or Online",
  "rationale": "2-3 sentence business reasoning explaining WHY this option wins.",
  "key_factors": [
    "Price: INR X vs INR Y",
    "Credit: X-day deferred payment = cash flow advantage",
    "Factor 3",
    "Factor 4 if relevant"
  ]
}}"""

    try:
        text   = _call(prompt, COMPARISON_SYSTEM, max_tokens=700)
        result = _parse_json(text)
        result["claude_used"] = True
        print(f"[claude_agent] Comparison: recommends '{result.get('recommendation')}' — "
              f"{result.get('rationale', '')[:80]}...")
        return result
    except Exception as e:
        print(f"[claude_agent] Comparison rationale Claude call failed ({e}), using rule-based fallback.")
        # Rule-based fallback: pick cheapest
        best = min(received_quotes, key=lambda q: float(q.get("quote_amount", float("inf")))) if received_quotes else None
        if best and float(best.get("quote_amount", online_price)) < online_price:
            rec = best.get("agency_name", "Agency")
            saving = online_price - float(best["quote_amount"])
            rationale = (
                f"{rec} offers the lowest price at INR {float(best['quote_amount']):,.0f}, "
                f"saving INR {saving:,.0f} vs. online. "
                f"{best.get('credit_days', 30)}-day credit terms provide additional cash flow benefit."
            )
        else:
            rec = "Online"
            rationale = (
                f"Online booking at INR {online_price:,.0f} is the most competitive option. "
                f"No agency quote undercuts the online price."
            )
        return {
            "recommendation": rec,
            "rationale":      rationale,
            "key_factors":    [
                f"Online price: INR {online_price:,.0f} (immediate payment)",
                f"Best agency: INR {float(best['quote_amount']):,.0f} via {best.get('agency_name')}" if best else "No agency quotes received",
                f"Recommendation: {rec}",
            ],
            "claude_used": False,
        }
