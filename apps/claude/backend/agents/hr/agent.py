"""
agents/hr/agent.py
───────────────────
HR Module — sub-module agents

Current sub-modules:
  travel/   ← Travel Desk Agent (LIVE)
  leave/    ← Leave Management Agent (Phase 2)
  onboarding/ ← Onboarding Agent (Phase 3)

This file contains the LeaveManagementAgent stub.
It is callable by the Travel Agent via the orchestrator
to check if an employee is on leave during travel dates —
eliminating the manual HR lookup that currently takes ~15 min/request.
"""
from __future__ import annotations
import uuid
from ..base_agent import BaseAgent
from ..registry import registry
from ..db import create_agent_run, update_run_status, save_run_result, get_conn


class LeaveManagementAgent(BaseAgent):
    """
    Automates leave conflict detection for any HR workflow.
    Travel agent calls this to check if employee is on approved leave
    during travel dates — no human needs to open Horilla manually.
    """

    @property
    def name(self) -> str:
        return "Leave Management Agent"

    @property
    def parent_module(self) -> str:
        return "hr"

    @property
    def module(self) -> str:
        return "hr_leave"

    @property
    def description(self) -> str:
        return (
            "Automatically checks employee leave status, detects travel/leave "
            "conflicts, and validates leave eligibility — eliminating manual "
            "Horilla lookups for every approval workflow."
        )

    @property
    def manpower_impact(self) -> list[str]:
        return [
            "HR executive: manually opening Horilla to check leave status (~15 min/request)",
            "HR executive: cross-checking travel dates against leave calendar (~10 min/request)",
            "Manager: manually verifying no leave conflicts before approving travel (~10 min/request)",
            "Admin: chasing HR for leave status update before processing request (~variable)",
        ]

    @property
    def version(self) -> str:
        return "1.0.0"

    @property
    def status(self) -> str:
        return "live"   # Now queries Horilla leave tables directly

    @property
    def supported_actions(self) -> list[str]:
        return ["check_leave", "validate_leave_balance", "get_leave_calendar"]

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def start(self, payload: dict, triggered_by: str = "system") -> str:
        run_id = str(uuid.uuid4())
        parent_run_id = payload.pop("_parent_run_id", None) or None
        action = payload.pop("_action", "check_leave")

        create_agent_run(
            run_id        = run_id,
            agent_type    = "leave_management",
            triggered_by  = triggered_by,
            metadata      = {**payload, "_action": action},
            module        = self.module,
            parent_run_id = parent_run_id,
        )

        result = self._dispatch(action, payload)
        save_run_result(run_id, result)
        update_run_status(run_id, "completed")
        return run_id

    def get_status(self, run_id: str) -> dict:
        from ..db import get_run_result
        data = get_run_result(run_id)
        if not data:
            return {"run_id": run_id, "status": "not_found", "messages": []}
        return {
            "run_id":  run_id,
            "module":  self.module,
            "status":  data.get("status", "unknown"),
            "result":  data.get("result", {}),
            "messages": [],
        }

    def resume(self, run_id: str, payload: dict) -> dict:
        return self.get_status(run_id)

    # ── Actions ───────────────────────────────────────────────────────────────

    def _dispatch(self, action: str, payload: dict) -> dict:
        if action == "check_leave":
            return self._check_leave(payload)
        if action == "validate_leave_balance":
            return self._validate_leave_balance(payload)
        if action == "get_leave_calendar":
            return self._get_leave_calendar(payload)
        return {"action": action, "status": "unsupported"}

    def _check_leave(self, payload: dict) -> dict:
        """
        Check if employee has approved leave on any of the given dates.
        Queries hr.leave_leaverequest directly — no manual Horilla lookup needed.

        Horilla leave request statuses: requested, approved, rejected, cancelled
        Table: hr.leave_leaverequest
          employee_id (FK→employee_employee.id)
          start_date, end_date, leave_type_id, status
        """
        employee_id = payload.get("employee_id", "")
        dates       = payload.get("dates", [])

        if not employee_id or not dates:
            return {"on_leave": False, "conflicts": [], "employee_id": employee_id,
                    "dates_checked": dates, "_no_input": True}

        conflicts = []
        try:
            with get_conn() as conn:
                with conn.cursor() as cur:
                    # Build a date list for the IN clause
                    date_list = ", ".join(f"'{d}'" for d in dates)
                    cur.execute(f"""
                        SELECT lr.id, lr.start_date::text, lr.end_date::text,
                               lr.status, lt.name AS leave_type
                        FROM hr.leave_leaverequest lr
                        LEFT JOIN hr.leave_leavetype lt ON lt.id = lr.leave_type_id
                        WHERE lr.employee_id = %s
                          AND lr.status = 'approved'
                          AND daterange(lr.start_date, lr.end_date + interval '1 day', '[)')
                              && daterange(
                                  (SELECT MIN(d::date) FROM (VALUES {date_list}) t(d)),
                                  (SELECT MAX(d::date) + interval '1 day' FROM (VALUES {date_list}) t(d)),
                                  '[)'
                              )
                    """, (employee_id,))
                    rows = cur.fetchall()

            for row in rows:
                conflicts.append({
                    "leave_id":   row[0],
                    "start_date": row[1],
                    "end_date":   row[2],
                    "status":     row[3],
                    "leave_type": row[4],
                })

            print(f"[LeaveAgent] check_leave for employee {employee_id}: "
                  f"{len(conflicts)} conflict(s) on {dates}")

        except Exception as e:
            print(f"[LeaveAgent] Horilla leave query failed: {e}")
            # Graceful fallback — don't block travel if leave DB unreachable
            return {"on_leave": False, "conflicts": [], "employee_id": employee_id,
                    "dates_checked": dates, "_db_error": str(e)}

        return {
            "on_leave":      len(conflicts) > 0,
            "conflicts":     conflicts,
            "employee_id":   employee_id,
            "dates_checked": dates,
            "_from_horilla": True,
        }

    def _validate_leave_balance(self, payload: dict) -> dict:
        """
        Check leave balance from hr.leave_leaveallocation.
        Queries how many days the employee has allocated vs used.
        """
        employee_id = payload.get("employee_id", "")
        leave_type  = payload.get("leave_type", "")  # e.g. "casual", "sick", "earned"

        try:
            with get_conn() as conn:
                with conn.cursor() as cur:
                    cur.execute("""
                        SELECT lt.name, la.total_days, la.used_days,
                               (la.total_days - la.used_days) AS remaining
                        FROM hr.leave_leaveallocation la
                        JOIN hr.leave_leavetype lt ON lt.id = la.leave_type_id
                        WHERE la.employee_id = %s
                          AND la.status = 'approved'
                        ORDER BY lt.name
                    """, (employee_id,))
                    rows = cur.fetchall()

            balance = {row[0].lower(): {"total": row[1], "used": row[2], "remaining": row[3]}
                       for row in rows}
            return {"has_balance": True, "balance": balance, "_from_horilla": True}

        except Exception as e:
            print(f"[LeaveAgent] leave balance query failed: {e}")
            return {"has_balance": True, "balance": {}, "_db_error": str(e)}

    def _get_leave_calendar(self, payload: dict) -> dict:
        """
        Return all approved leaves for a date range (team calendar view).
        Used by managers to see who is away.
        """
        start_date = payload.get("start_date", "")
        end_date   = payload.get("end_date", "")
        department = payload.get("department", "")

        if not start_date or not end_date:
            return {"calendar": [], "conflicts": []}

        try:
            with get_conn() as conn:
                with conn.cursor() as cur:
                    dept_filter = ""
                    params = [start_date, end_date]
                    if department:
                        dept_filter = "AND e.department_id IN (SELECT id FROM hr.base_department WHERE department = %s)"
                        params.append(department)

                    cur.execute(f"""
                        SELECT
                            lr.employee_id,
                            e.employee_first_name || ' ' || e.employee_last_name AS name,
                            lt.name AS leave_type,
                            lr.start_date::text, lr.end_date::text
                        FROM hr.leave_leaverequest lr
                        JOIN hr.employee_employee e ON e.id = lr.employee_id
                        JOIN hr.leave_leavetype lt  ON lt.id = lr.leave_type_id
                        WHERE lr.status = 'approved'
                          AND lr.start_date <= %s::date
                          AND lr.end_date   >= %s::date
                          {dept_filter}
                        ORDER BY lr.start_date
                    """, params)
                    rows = cur.fetchall()

            calendar = [
                {"employee_id": r[0], "name": r[1], "leave_type": r[2],
                 "start_date": r[3], "end_date": r[4]}
                for r in rows
            ]
            return {"calendar": calendar, "conflicts": [], "_from_horilla": True}

        except Exception as e:
            print(f"[LeaveAgent] leave calendar query failed: {e}")
            return {"calendar": [], "conflicts": [], "_db_error": str(e)}


# ── Auto-register ─────────────────────────────────────────────────────────────
registry.register(LeaveManagementAgent())
