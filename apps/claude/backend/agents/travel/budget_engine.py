"""
agents/travel/budget_engine.py
───────────────────────────────
Checks employee travel spend against monthly budget limits.
"""
from datetime import datetime
from ..db import get_budget_limit, get_conn


def check_budget(
    travel_type: str,
    travel_class: str,
    estimated_cost: float,
    department_id: str | None = None,
    month: int | None = None,
    year: int | None = None,
) -> dict:
    """
    Returns:
        {
            limit: float,
            exceeded: bool,
            overage: float,
            ytd_spend: float,
        }
    """
    now = datetime.now()
    month = month or now.month
    year  = year  or now.year

    limit = get_budget_limit(travel_type, travel_class, month, year, department_id)

    if limit is None:
        # No budget configured → treat as unlimited but flag for review
        return {
            "limit":    0.0,
            "exceeded": False,
            "overage":  0.0,
            "note":     "No budget configured for this travel type/class.",
        }

    exceeded = estimated_cost > limit
    overage  = max(0.0, estimated_cost - limit)

    return {
        "limit":    limit,
        "exceeded": exceeded,
        "overage":  overage,
        "note":     "",
    }


def get_ytd_spend(employee_id: str, travel_type: str, year: int | None = None) -> float:
    """Total approved travel spend for this employee this year."""
    year = year or datetime.now().year
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT COALESCE(SUM(total_cost), 0) as total
                FROM agents.travel_register
                WHERE employee_id = %s
                  AND travel_type = %s
                  AND EXTRACT(YEAR FROM created_at) = %s
                  AND status != 'cancelled'
                """,
                (employee_id, travel_type, year),
            )
            row = cur.fetchone()
            return float(row["total"]) if row else 0.0
