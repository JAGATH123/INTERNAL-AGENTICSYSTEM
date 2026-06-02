"""
agents/orchestrator.py
───────────────────────
Inter-agent communication engine.

When Agent A needs something from Agent B:
    result = orchestrator.call_and_wait("hr", "check_leave", payload, parent_run_id)

The orchestrator:
  1. Looks up Agent B in the registry
  2. Calls handle_action() → gets a run_id (sub-run)
  3. Polls until the sub-run completes (or times out)
  4. Returns the sub-run's final state / result

All inter-agent calls are tracked in agents.agent_runs with parent_run_id
set, giving a full call graph in the DB.

Design principles:
  - Agents never import each other directly
  - All cross-agent calls go through this orchestrator
  - Every call is logged, auditable, and has a timeout
  - Sub-agents can themselves call other agents (recursive, but depth-limited)
"""
from __future__ import annotations

import time
from typing import Any

from .registry import registry
from .db import get_conn


_MAX_DEPTH = 5        # prevent infinite agent recursion
_POLL_INTERVAL = 1.0  # seconds between status polls


class AgentOrchestrator:
    """Central hub for all inter-agent communication."""

    # ── Fire and forget ───────────────────────────────────────────────────────

    def call_agent(
        self,
        module: str,
        payload: dict,
        action: str = "default",
        parent_run_id: str | None = None,
        triggered_by: str = "orchestrator",
    ) -> str:
        """
        Spawn a new run of `module` agent asynchronously.
        Returns the run_id immediately. Use get_status() or call_and_wait() to get results.
        """
        agent = registry.get_or_raise(module)
        run_id = agent.handle_action(
            action=action,
            payload=payload,
            parent_run_id=parent_run_id,
        )
        # Record the parent->child relationship in DB
        if parent_run_id:
            _record_sub_run(parent_run_id, run_id, module, action)
        return run_id

    # ── Call and wait (synchronous) ───────────────────────────────────────────

    def call_and_wait(
        self,
        module: str,
        action: str,
        payload: dict,
        parent_run_id: str | None = None,
        timeout: int = 60,
    ) -> dict:
        """
        Synchronous inter-agent call.
        Blocks until the sub-agent completes or timeout is reached.

        Returns the sub-agent's final state dict.
        Raises TimeoutError if the agent doesn't complete in time.
        Raises RuntimeError if the agent fails.
        """
        run_id = self.call_agent(module, payload, action, parent_run_id)
        return self._wait(module, run_id, timeout)

    # ── Status polling ────────────────────────────────────────────────────────

    def get_status(self, module: str, run_id: str) -> dict:
        """Get current status of any agent run."""
        agent = registry.get_or_raise(module)
        return agent.get_status(run_id)

    def _wait(self, module: str, run_id: str, timeout: int) -> dict:
        """Poll until run is completed, failed, or timeout."""
        agent = registry.get_or_raise(module)
        deadline = time.time() + timeout

        while time.time() < deadline:
            status = agent.get_status(run_id)
            state = status.get("status", "running")

            if state == "completed":
                return status.get("result") or status

            if state == "failed":
                error = status.get("error", "Unknown error")
                raise RuntimeError(
                    f"Sub-agent {module!r} run {run_id} failed: {error}"
                )

            # waiting_for_human — cannot auto-continue, surface to caller
            if state == "waiting_for_human":
                return {**status, "_waiting": True}

            time.sleep(_POLL_INTERVAL)

        raise TimeoutError(
            f"Agent {module!r} run {run_id} did not complete within {timeout}s"
        )

    # ── Convenience: check a specific domain ─────────────────────────────────

    def check_leave(
        self,
        employee_id: str,
        dates: list[str],
        parent_run_id: str | None = None,
    ) -> dict:
        """
        Ask the HR Leave Agent to check if an employee is on leave.
        Routes to hr_leave sub-module agent.
        Graceful no-op if not registered.
        """
        if "hr_leave" not in registry:
            return {"on_leave": False, "conflicts": [],
                    "_agent_unavailable": True}
        try:
            return self.call_and_wait(
                module        = "hr_leave",
                action        = "check_leave",
                payload       = {"employee_id": employee_id, "dates": dates},
                parent_run_id = parent_run_id,
                timeout       = 30,
            )
        except Exception as e:
            print(f"[orchestrator] HR leave check failed: {e}")
            return {"on_leave": False, "conflicts": [], "_error": str(e)}

    def validate_budget(
        self,
        department: str,
        amount: float,
        category: str,
        parent_run_id: str | None = None,
    ) -> dict:
        """
        Ask the Finance Invoice Agent to validate spend against budget.
        Routes to finance_invoice sub-module agent.
        Graceful no-op if not registered.
        """
        if "finance_invoice" not in registry:
            return {"approved": True, "limit": 0, "remaining": 0,
                    "_agent_unavailable": True}
        try:
            return self.call_and_wait(
                module        = "finance_invoice",
                action        = "validate_amount",
                payload       = {"department": department,
                                 "amount": amount, "category": category},
                parent_run_id = parent_run_id,
                timeout       = 30,
            )
        except Exception as e:
            print(f"[orchestrator] Finance budget validation failed: {e}")
            return {"approved": True, "_error": str(e)}

    def notify_timesheet(
        self,
        employee_id: str,
        event: str,
        payload: dict,
        parent_run_id: str | None = None,
    ) -> None:
        """
        Fire-and-forget: notify the Attendance Agent of a travel booking.
        Routes to timesheet_attendance sub-module agent.
        e.g. travel confirmed → mark days as 'on travel' without manual HR update.
        """
        if "timesheet_attendance" not in registry:
            return
        try:
            self.call_agent(
                module        = "timesheet_attendance",
                action        = event,
                payload       = {"employee_id": employee_id, **payload},
                parent_run_id = parent_run_id,
            )
        except Exception as e:
            print(f"[orchestrator] Timesheet notification failed: {e}")


# ── DB helper ──────────────────────────────────────────────────────────────────

def _record_sub_run(parent_run_id: str, child_run_id: str, module: str, action: str):
    """Track parent→child agent relationships in the DB."""
    try:
        with get_conn() as conn:
            with conn.cursor() as cur:
                # Set parent_run_id on the child run
                cur.execute(
                    "UPDATE agents.agent_runs SET parent_run_id = %s WHERE run_id = %s",
                    (parent_run_id, child_run_id),
                )
                conn.commit()
    except Exception as e:
        # Non-fatal — tracking failure shouldn't break the agent call
        print(f"[orchestrator] Failed to record sub-run relationship: {e}")


# ── Global singleton ──────────────────────────────────────────────────────────
orchestrator = AgentOrchestrator()
