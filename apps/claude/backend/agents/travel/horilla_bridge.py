"""
agents/travel/horilla_bridge.py
────────────────────────────────
Direct SQL bridge between the Travel Desk Agent and Horilla's HR tables.

Horilla owns the source of truth for:
  - hr.travel_travelrequest   — employee travel requisitions
  - hr.travel_travelbooking   — confirmed bookings (PNR, vendor, cost)
  - hr.employee_employee      — employee identity

This module provides:
  - read_pending_requests()   — fetch approved requests waiting for travel desk
  - read_request(id)          — fetch one Horilla request by ID
  - update_status()           — write agent decision back to Horilla record
  - create_booking()          — create hr.travel_travelbooking after confirmation

Design: raw psycopg2 SQL only (no Django ORM).  The agent lives in the
FastAPI process and cannot import Django models.

Horilla table schema (inferred from travel/models.py):
  hr.travel_travelrequest
    id, employee_id (FK→employee_employee), employee_name, department,
    designation, travel_type, travel_class, travel_from, travel_to,
    departure_date, return_date, status, purpose_id, description,
    advance_requested, advance_amount, lodging_required, created_at

  hr.travel_travelbooking
    id, request_id (FK→travelrequest), pnr, vendor, booking_date,
    amount, remarks, created_at
"""
from __future__ import annotations

from datetime import datetime
from typing import Optional

from ..db import get_conn


# ── Horilla table names (schema qualified) ────────────────────────────────────
_TR   = "hr.travel_travelrequest"
_TB   = "hr.travel_travelbooking"
_EMP  = "hr.employee_employee"
_DEPT = "hr.base_department"


# ── Read pending travel requests from Horilla ─────────────────────────────────

def read_pending_requests(limit: int = 50) -> list[dict]:
    """
    Return Horilla travel requests that are approved and waiting for the
    Travel Desk to action (status = 'approved').

    Returns list of dicts matching TravelState keys so the agent can
    start a run directly from a Horilla record.
    """
    sql = f"""
        SELECT
            tr.id,
            tr.employee_id,
            tr.employee_name,
            tr.department,
            tr.designation,
            tr.travel_type,
            tr.travel_class,
            tr.travel_from,
            tr.travel_to,
            tr.departure_date::text,
            tr.return_date::text,
            tr.status,
            tr.description,
            COALESCE(tr.advance_requested, false) AS advance_requested,
            COALESCE(tr.advance_amount, 0)        AS advance_amount,
            tr.created_at::text,
            e.badge_id
        FROM {_TR} tr
        LEFT JOIN {_EMP} e ON e.id = tr.employee_id
        WHERE tr.status = 'approved'
        ORDER BY tr.created_at DESC
        LIMIT %s
    """
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (limit,))
                cols = [d[0] for d in cur.description]
                rows = cur.fetchall()
        return [dict(zip(cols, row)) for row in rows]
    except Exception as e:
        print(f"[horilla_bridge] read_pending_requests failed: {e}")
        return []


def read_request(horilla_request_id: int) -> dict | None:
    """Fetch one Horilla travel request by primary key."""
    sql = f"""
        SELECT
            tr.id,
            tr.employee_id,
            tr.employee_name,
            tr.department,
            tr.designation,
            tr.travel_type,
            tr.travel_class,
            tr.travel_from,
            tr.travel_to,
            tr.departure_date::text,
            tr.return_date::text,
            tr.status,
            tr.description,
            COALESCE(tr.advance_requested, false) AS advance_requested,
            COALESCE(tr.advance_amount, 0)        AS advance_amount,
            tr.created_at::text,
            e.badge_id
        FROM {_TR} tr
        LEFT JOIN {_EMP} e ON e.id = tr.employee_id
        WHERE tr.id = %s
    """
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (horilla_request_id,))
                cols = [d[0] for d in cur.description]
                row  = cur.fetchone()
        return dict(zip(cols, row)) if row else None
    except Exception as e:
        print(f"[horilla_bridge] read_request({horilla_request_id}) failed: {e}")
        return None


def horilla_request_to_state(hr: dict) -> dict:
    """
    Map a Horilla travel_request row to a TravelState-compatible dict.
    Use this when triggering the agent from a Horilla record.
    """
    return {
        "employee_id":           str(hr.get("employee_id", "")),
        "employee_name":         hr.get("employee_name", ""),
        "department":            hr.get("department", ""),
        "job_position":          hr.get("designation", ""),
        "travel_type":           hr.get("travel_type", "domestic"),
        "travel_class":          hr.get("travel_class", "economy"),
        "travel_from":           hr.get("travel_from", ""),
        "travel_to":             hr.get("travel_to", ""),
        "departure_date":        _date_str(hr.get("departure_date")),
        "return_date":           _date_str(hr.get("return_date")),
        "purpose":               hr.get("description", ""),
        "advance_requested":     hr.get("advance_requested", False),
        # Link back so the agent can update Horilla on completion
        "_horilla_request_id":   hr.get("id"),
    }


# ── Write agent decision back to Horilla ──────────────────────────────────────

def update_status(horilla_request_id: int, status: str, remarks: str = "") -> bool:
    """
    Write the agent's decision back to the Horilla TravelRequest record.

    Valid status values (from Horilla's TravelRequest.STATUS):
      pending_hr | pending_manager | pending_hod | approved |
      booked | completed | rejected | cancelled
    """
    allowed = {"pending_hr", "pending_manager", "pending_hod",
               "approved", "booked", "completed", "rejected", "cancelled"}
    if status not in allowed:
        print(f"[horilla_bridge] Invalid status {status!r}")
        return False

    sql = f"""
        UPDATE {_TR}
        SET status = %s,
            description = CONCAT(description, '\n[Agent] ', %s, ' — ', %s)
        WHERE id = %s
    """
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(sql, (
                    status,
                    status,
                    remarks or f"Updated by Travel Desk Agent at {datetime.utcnow().isoformat()}",
                    horilla_request_id,
                ))
            conn.commit()
        return True
    except Exception as e:
        print(f"[horilla_bridge] update_status failed: {e}")
        return False


def create_booking(
    horilla_request_id: int,
    pnr:           str,
    vendor:        str,
    amount:        float,
    booking_date:  str,
    remarks:       str = "",
) -> bool:
    """
    Create a hr.travel_travelbooking entry after the agent confirms the booking.
    Also updates the TravelRequest status to 'booked'.

    Note: Horilla's TravelBooking model may have different exact column names
    depending on Horilla version.  This targets the schema generated by the
    models in travel/models.py.
    """
    insert_sql = f"""
        INSERT INTO {_TB}
            (request_id, pnr, vendor, amount, booking_date, remarks, created_at)
        VALUES (%s, %s, %s, %s, %s, %s, now())
        ON CONFLICT DO NOTHING
    """
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                cur.execute(insert_sql, (
                    horilla_request_id, pnr, vendor, amount, booking_date, remarks
                ))
            conn.commit()
        # Update travel request status to booked
        update_status(horilla_request_id, "booked", f"Booked via Travel Desk Agent — PNR: {pnr}")
        return True
    except Exception as e:
        print(f"[horilla_bridge] create_booking failed: {e}")
        return False


# ── Helper ────────────────────────────────────────────────────────────────────

def _date_str(value) -> str:
    """Normalize a date/datetime string to YYYY-MM-DD."""
    if not value:
        return ""
    s = str(value)
    # Horilla stores "YYYY-MM-DD HH:MM:SS" or just "YYYY-MM-DD"
    return s[:10]
