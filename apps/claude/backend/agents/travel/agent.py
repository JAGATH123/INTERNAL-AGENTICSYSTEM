"""
agents/travel/agent.py
───────────────────────
TravelDeskAgent — implements BaseAgent for the travel module.

Registered into the global registry at import time.
Other agents can call it via:
    orchestrator.call_agent("travel", payload, action="start_booking")
"""
from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

from ..base_agent import BaseAgent
from ..registry import registry
from ..db import (
    create_agent_run, update_run_status, get_pending_approvals,
    get_approval, record_approval_decision, save_run_result,
)
from .graph import travel_graph
from langgraph.types import Command


_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="travel-agent")


class TravelDeskAgent(BaseAgent):

    @property
    def name(self) -> str:
        return "Travel Desk Agent"

    @property
    def parent_module(self) -> str:
        return "hr"   # Travel is a sub-module of HR

    @property
    def module(self) -> str:
        return "travel"

    @property
    def description(self) -> str:
        return (
            "Automates the full travel booking lifecycle: eligibility check, "
            "budget validation, RFQ to agencies, price comparison report, "
            "and management approval — powered by Claude AI."
        )

    @property
    def manpower_impact(self) -> list[str]:
        return [
            "Travel coordinator: manually emailing agencies for quotes (~2 hrs/request)",
            "Finance team: manually comparing vendor quotes and writing report (~1 hr/request)",
            "HR team: manually checking budget limits and routing override requests (~30 min/request)",
            "Management: manually reviewing quotes without structured comparison (~20 min/request)",
            "Admin: manually updating travel register after booking (~15 min/request)",
        ]

    @property
    def version(self) -> str:
        return "1.1.0"

    @property
    def status(self) -> str:
        return "live"

    @property
    def supported_actions(self) -> list[str]:
        return ["start_booking", "get_booking_status", "cancel_booking"]

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    def start(self, payload: dict, triggered_by: str = "system") -> str:
        run_id = str(uuid.uuid4())
        parent_run_id = payload.pop("_parent_run_id", None) or None

        create_agent_run(
            run_id       = run_id,
            agent_type   = "travel_desk",
            triggered_by = triggered_by,
            metadata     = payload,
            module       = self.module,
            parent_run_id= parent_run_id,
        )

        initial_state = {
            "run_id":         run_id,
            "request_id":     payload.get("request_id", ""),
            "triggered_by":   triggered_by,
            "employee_id":    payload.get("employee_id", ""),
            "employee_name":  payload.get("employee_name", ""),
            "department":     payload.get("department", ""),
            "travel_type":    payload.get("travel_type", "domestic"),
            "travel_class":   payload.get("travel_class", "economy"),
            "travel_from":    payload.get("travel_from", ""),
            "travel_to":      payload.get("travel_to", ""),
            "departure_date": payload.get("departure_date", ""),
            "return_date":    payload.get("return_date", ""),
            "purpose":        payload.get("purpose", ""),
            "estimated_cost": float(payload.get("estimated_cost", 0)),
            "pax":            int(payload.get("pax", 1)),
            "messages":       [],
        }

        _executor.submit(self._run_graph, initial_state, run_id)
        return run_id

    def get_status(self, run_id: str) -> dict:
        config   = {"configurable": {"thread_id": run_id}}
        try:
            snapshot = travel_graph.get_state(config)
        except Exception as exc:
            return {"run_id": run_id, "status": "failed", "error": str(exc), "messages": []}

        if not snapshot or not snapshot.values:
            return {"run_id": run_id, "status": "not_found", "error": "Run not found", "messages": []}

        state = snapshot.values
        pending_approvals = get_pending_approvals()
        pending = next((a for a in pending_approvals if a.get("run_id") == run_id), None)

        is_interrupted = bool(snapshot.next)
        if state.get("error"):
            status = "failed"
        elif is_interrupted:
            status = "waiting_for_human"
        elif state.get("current_node") == "update_register":
            status = "completed"
        else:
            status = "running"

        return {
            "run_id":           run_id,
            "module":           self.module,
            "current_node":     state.get("current_node", ""),
            "status":           status,
            "error":            state.get("error", ""),
            "messages":         state.get("messages") or [],
            "pending_approval": pending,
            "result":           state if status == "completed" else None,
        }

    def resume(self, run_id: str, payload: dict) -> dict:
        config = {"configurable": {"thread_id": run_id}}
        try:
            result = travel_graph.invoke(Command(resume=payload), config=config)
            if result and result.get("current_node") == "update_register":
                save_run_result(run_id, result)
            return result or {}
        except Exception as exc:
            update_run_status(run_id, "failed")
            raise

    # ── Internal ──────────────────────────────────────────────────────────────

    def _run_graph(self, initial_state: dict, run_id: str):
        config = {"configurable": {"thread_id": run_id}}
        try:
            result = travel_graph.invoke(initial_state, config=config)
            if result and result.get("current_node") == "update_register":
                save_run_result(run_id, result)
        except Exception as exc:
            update_run_status(run_id, "failed")
            print(f"[TravelDeskAgent] Graph error for run {run_id}: {exc}")


# ── Auto-register ─────────────────────────────────────────────────────────────
_agent_instance = TravelDeskAgent()
registry.register(_agent_instance)
