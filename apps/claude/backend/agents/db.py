"""
agents/db.py
────────────
Shared database helpers for the agents schema.
Uses the same DATABASE_URL as the platform backend.
"""
import os
import uuid
from datetime import datetime, timezone
from typing import Any

import json
from datetime import date
from decimal import Decimal

import psycopg2
from psycopg2.extras import RealDictCursor, Json


def _json_serial(obj):
    """Fallback serializer for types psycopg2 Json can't handle."""
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    if isinstance(obj, Decimal):
        return float(obj)
    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")


def _Json(data) -> Json:
    """psycopg2 Json wrapper with datetime/Decimal support."""
    return Json(data, dumps=lambda x: json.dumps(x, default=_json_serial))

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    "postgresql://postgres:Lof%40123@localhost:5432/lof_internal",
)

# ── psycopg2 connection (sync, used by LangGraph nodes) ──────────────────────

def get_conn():
    return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)


# ── Agent run helpers ─────────────────────────────────────────────────────────

def create_agent_run(
    run_id: str,
    agent_type: str,
    triggered_by: str,
    metadata: dict,
    module: str = "travel",
    parent_run_id: str | None = None,
) -> str:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO agents.agent_runs
                    (run_id, agent_type, module, triggered_by, status, metadata, parent_run_id)
                VALUES (%s, %s, %s, %s, 'running', %s, %s)
                ON CONFLICT (run_id) DO NOTHING
                RETURNING run_id
                """,
                (run_id, agent_type, module, triggered_by, _Json(metadata), parent_run_id),
            )
            conn.commit()
    return run_id


def save_run_result(run_id: str, result: dict):
    """Store the final output of a completed run so other agents can retrieve it."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE agents.agent_runs SET result = %s WHERE run_id = %s",
                (_Json(result), run_id),
            )
            conn.commit()


def get_run_result(run_id: str) -> dict | None:
    """Retrieve the stored result of a completed run."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT result, status FROM agents.agent_runs WHERE run_id = %s",
                (run_id,),
            )
            row = cur.fetchone()
            if not row:
                return None
            return {"result": dict(row["result"] or {}), "status": row["status"]}


def update_run_status(run_id: str, status: str):
    with get_conn() as conn:
        with conn.cursor() as cur:
            completed_at = datetime.now(timezone.utc) if status in ("completed", "failed") else None
            cur.execute(
                """
                UPDATE agents.agent_runs
                SET status = %s, completed_at = %s
                WHERE run_id = %s
                """,
                (status, completed_at, run_id),
            )
            conn.commit()


# ── Human approval helpers ────────────────────────────────────────────────────

def create_approval_request(
    run_id: str,
    approval_type: str,
    requested_from: str,
    context: dict,
    deadline_hours: int = 24,
    assigned_to: str | None = None,
) -> str:
    approval_id = str(uuid.uuid4())
    from datetime import timedelta
    deadline = datetime.now(timezone.utc) + timedelta(hours=deadline_hours)
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO agents.human_approvals
                    (id, run_id, approval_type, requested_from, assigned_to,
                     context, decision, deadline)
                VALUES (%s, %s, %s, %s, %s, %s, 'pending', %s)
                """,
                (approval_id, run_id, approval_type, requested_from,
                 assigned_to, _Json(context), deadline),
            )
            conn.commit()
    return approval_id


def get_approval(approval_id: str) -> dict | None:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT * FROM agents.human_approvals WHERE id = %s",
                (approval_id,),
            )
            row = cur.fetchone()
            return dict(row) if row else None


def get_pending_approvals(requested_from: str | None = None) -> list[dict]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            if requested_from:
                cur.execute(
                    """
                    SELECT ha.*, ar.metadata, ar.agent_type
                    FROM agents.human_approvals ha
                    JOIN agents.agent_runs ar ON ha.run_id = ar.run_id
                    WHERE ha.decision = 'pending' AND ha.requested_from = %s
                    ORDER BY ha.requested_at DESC
                    """,
                    (requested_from,),
                )
            else:
                cur.execute(
                    """
                    SELECT ha.*, ar.metadata, ar.agent_type
                    FROM agents.human_approvals ha
                    JOIN agents.agent_runs ar ON ha.run_id = ar.run_id
                    WHERE ha.decision = 'pending'
                    ORDER BY ha.requested_at DESC
                    """
                )
            return [dict(r) for r in cur.fetchall()]


def record_approval_decision(
    approval_id: str,
    decision: str,
    decision_by: str,
    decision_note: str = "",
):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE agents.human_approvals
                SET decision = %s, decision_by = %s,
                    decision_note = %s, decided_at = now()
                WHERE id = %s
                """,
                (decision, decision_by, decision_note, approval_id),
            )
            conn.commit()


# ── Budget helpers ────────────────────────────────────────────────────────────

def get_budget_limit(
    travel_type: str,
    travel_class: str,
    month: int,
    year: int,
    department_id: str | None = None,
) -> float | None:
    with get_conn() as conn:
        with conn.cursor() as cur:
            # Try department-specific first, fall back to global
            cur.execute(
                """
                SELECT per_person_limit FROM agents.budget_config
                WHERE fiscal_year = %s AND month = %s
                  AND travel_type = %s AND travel_class = %s
                  AND (department_id = %s OR department_id IS NULL)
                ORDER BY department_id NULLS LAST
                LIMIT 1
                """,
                (year, month, travel_type, travel_class, department_id),
            )
            row = cur.fetchone()
            return float(row["per_person_limit"]) if row else None


# ── Agency helpers ────────────────────────────────────────────────────────────

def get_active_agencies(travel_type: str | None = None) -> list[dict]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            if travel_type:
                cur.execute(
                    """
                    SELECT * FROM agents.travel_agencies
                    WHERE is_active = true AND %s = ANY(specialization)
                    ORDER BY rating DESC NULLS LAST
                    """,
                    (travel_type,),
                )
            else:
                cur.execute(
                    "SELECT * FROM agents.travel_agencies WHERE is_active = true ORDER BY rating DESC NULLS LAST"
                )
            return [dict(r) for r in cur.fetchall()]


def save_agency_quote(
    run_id: str,
    agency_id: str,
    quote_amount: float,
    quote_details: dict,
):
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE agents.agency_quotes
                SET quote_received = true, quote_amount = %s,
                    quote_details = %s, received_at = now()
                WHERE run_id = %s AND agency_id = %s
                """,
                (quote_amount, _Json(quote_details), run_id, agency_id),
            )
            conn.commit()


def create_rfq_records(run_id: str, agency_ids: list[str], deadline_hours: int = 24):
    from datetime import timedelta
    deadline = datetime.now(timezone.utc) + timedelta(hours=deadline_hours)
    with get_conn() as conn:
        with conn.cursor() as cur:
            for agency_id in agency_ids:
                cur.execute(
                    """
                    INSERT INTO agents.agency_quotes
                        (run_id, agency_id, rfq_sent_at, rfq_deadline)
                    VALUES (%s, %s, now(), %s)
                    ON CONFLICT DO NOTHING
                    """,
                    (run_id, agency_id, deadline),
                )
            conn.commit()


def get_quotes_for_run(run_id: str) -> list[dict]:
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT aq.*, ta.name as agency_name, ta.credit_days
                FROM agents.agency_quotes aq
                JOIN agents.travel_agencies ta ON aq.agency_id = ta.id
                WHERE aq.run_id = %s
                """,
                (run_id,),
            )
            return [dict(r) for r in cur.fetchall()]


# ── Agent runs list ──────────────────────────────────────────────────────────

def get_recent_runs(limit: int = 30, module: str = "travel") -> list[dict]:
    """Return most recent agent runs with summary info."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT
                    ar.run_id, ar.agent_type, ar.module, ar.triggered_by,
                    ar.status, ar.created_at, ar.completed_at,
                    ar.metadata,
                    COUNT(ha.id) FILTER (WHERE ha.decision = 'pending') AS pending_approvals
                FROM agents.agent_runs ar
                LEFT JOIN agents.human_approvals ha ON ha.run_id = ar.run_id
                WHERE ar.module = %s
                GROUP BY ar.run_id, ar.agent_type, ar.module, ar.triggered_by,
                         ar.status, ar.created_at, ar.completed_at, ar.metadata
                ORDER BY ar.created_at DESC
                LIMIT %s
                """,
                (module, limit),
            )
            return [dict(r) for r in cur.fetchall()]


def get_travel_register(limit: int = 20) -> list[dict]:
    """Return recent travel register entries."""
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT tr.*, ta.name as agency_name
                FROM agents.travel_register tr
                LEFT JOIN agents.travel_agencies ta ON tr.agency_id = ta.id
                ORDER BY tr.created_at DESC
                LIMIT %s
                """,
                (limit,),
            )
            return [dict(r) for r in cur.fetchall()]


# ── Travel register helpers ───────────────────────────────────────────────────

def insert_travel_register(data: dict) -> str:
    reg_id = str(uuid.uuid4())
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO agents.travel_register
                    (id, run_id, employee_id, employee_name, department,
                     travel_type, route, departure_date, return_date,
                     booked_via, agency_id, total_cost, status)
                VALUES
                    (%(id)s, %(run_id)s, %(employee_id)s, %(employee_name)s,
                     %(department)s, %(travel_type)s, %(route)s,
                     %(departure_date)s, %(return_date)s, %(booked_via)s,
                     %(agency_id)s, %(total_cost)s, 'booked')
                """,
                {"id": reg_id, **data},
            )
            conn.commit()
    return reg_id
