"""
agents/travel/router.py
────────────────────────
FastAPI endpoints for the Travel Desk Agent.

Endpoints:
  POST /agents/travel/start                — Start a new travel run
  GET  /agents/travel/runs/{run_id}        — Poll run status + audit log
  GET  /agents/approvals                   — List pending approvals for current user
  GET  /agents/approvals/{approval_id}     — Get single approval detail
  POST /agents/approvals/{approval_id}/decide — Submit HR/admin/management decision
"""
from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from langgraph.types import Command

from ..db import (
    create_agent_run,
    get_pending_approvals,
    get_approval,
    record_approval_decision,
    update_run_status,
    get_recent_runs,
    get_travel_register,
    get_active_agencies,
)
from .graph import travel_graph

router = APIRouter(prefix="/agents", tags=["travel-agent"])

# Runs synchronous LangGraph invocations in a thread pool
_executor = ThreadPoolExecutor(max_workers=4, thread_name_prefix="travel-agent")


# ── Pydantic schemas ──────────────────────────────────────────────────────────

class TravelStartRequest(BaseModel):
    employee_id:    str
    employee_name:  str
    department:     str = ""
    travel_type:    str = Field(..., pattern="^(domestic|international)$")
    travel_class:   str = Field(..., pattern="^(economy|business|first)$")
    travel_from:    str
    travel_to:      str
    departure_date: str
    return_date:    str
    purpose:        str = ""
    estimated_cost: float = 0.0
    pax:            int = 1
    request_id:     str = ""     # Horilla TravelRequest PK (optional)


class ApprovalDecision(BaseModel):
    decision:    str               # 'approved' | 'rejected' | 'online' | '<agency_id>'
    reason:      str = ""
    note:        str = ""


class RunStatusResponse(BaseModel):
    run_id:       str
    current_node: str
    status:       str
    error:        str
    messages:     list[dict]
    pending_approval: dict | None = None


# ── Helper: run graph in thread ───────────────────────────────────────────────

def _invoke_graph(initial_state: dict, run_id: str) -> dict:
    """
    Execute the travel graph synchronously (called in a thread-pool worker).
    Returns the final state snapshot after the graph pauses or completes.
    """
    config = {"configurable": {"thread_id": run_id}}
    try:
        result = travel_graph.invoke(initial_state, config=config)
        return result or {}
    except Exception as exc:
        update_run_status(run_id, "failed")
        print(f"[travel_router] Graph error for run {run_id}: {exc}")
        raise


def _resume_graph(run_id: str, resume_payload: dict) -> dict:
    """Resume an interrupted graph with a human decision."""
    config = {"configurable": {"thread_id": run_id}}
    try:
        result = travel_graph.invoke(
            Command(resume=resume_payload),
            config=config,
        )
        return result or {}
    except Exception as exc:
        update_run_status(run_id, "failed")
        print(f"[travel_router] Resume error for run {run_id}: {exc}")
        raise


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get("/travel/horilla/pending")
async def list_horilla_pending(limit: int = 50):
    """
    List travel requests in Horilla that are approved and waiting for
    the Travel Desk Agent to process (status = 'approved').

    Used by the Agent Dashboard to show which Horilla requests haven't
    been picked up by the agent yet, so admins can trigger them manually.
    """
    try:
        from .horilla_bridge import read_pending_requests
        requests = read_pending_requests(limit=limit)
        return {"requests": requests, "count": len(requests), "source": "horilla"}
    except Exception as e:
        # Horilla DB may not be accessible in all environments
        return {"requests": [], "count": 0, "source": "horilla", "error": str(e)}


@router.post("/travel/horilla/{horilla_request_id}/trigger")
async def trigger_from_horilla(horilla_request_id: int):
    """
    Trigger the Travel Desk Agent for a Horilla travel request.

    Reads the request from Horilla, converts it to agent state,
    and starts a new run. The run_id is returned for polling.
    """
    from .horilla_bridge import read_request, horilla_request_to_state
    hr = read_request(horilla_request_id)
    if not hr:
        raise HTTPException(404, f"Horilla request {horilla_request_id} not found")

    run_id = str(uuid.uuid4())
    state  = horilla_request_to_state(hr)
    state["run_id"]       = run_id
    state["triggered_by"] = "horilla_bridge"

    create_agent_run(
        run_id      = run_id,
        agent_type  = "travel_desk",
        triggered_by= "horilla_bridge",
        metadata    = {"horilla_request_id": horilla_request_id, **state},
        module      = "travel",
    )

    import asyncio
    loop = asyncio.get_running_loop()
    loop.run_in_executor(_executor, _invoke_graph, state, run_id)

    return {"run_id": run_id, "horilla_request_id": horilla_request_id, "status": "started"}


@router.get("/travel/agencies")
async def list_agencies():
    """List all active travel agencies (used by dashboard for vendor selection)."""
    agencies = get_active_agencies()
    return {
        "agencies": [{"id": str(a["id"]), "name": a["name"]} for a in agencies],
        "count": len(agencies),
    }


@router.get("/travel/runs")
async def list_runs(limit: int = 30):
    """List recent travel agent runs with metadata."""
    runs = get_recent_runs(limit=limit, module="travel")
    return {"runs": runs, "count": len(runs)}


@router.get("/travel/register")
async def list_register(limit: int = 20):
    """List confirmed travel bookings from the register."""
    entries = get_travel_register(limit=limit)
    return {"entries": entries, "count": len(entries)}


@router.post("/travel/start")
async def start_travel_run(
    req: TravelStartRequest,
):
    """
    Kick off a new travel desk agent run.

    The graph runs asynchronously in a thread.  Poll
    GET /agents/travel/runs/{run_id} for progress and pending approvals.
    """
    run_id = str(uuid.uuid4())

    create_agent_run(
        run_id      = run_id,
        agent_type  = "travel_desk",
        triggered_by= req.employee_id,
        metadata    = req.model_dump(),
        module      = "travel",
    )

    initial_state: dict = {
        "run_id":         run_id,
        "request_id":     req.request_id,
        "triggered_by":   req.employee_id,
        "employee_id":    req.employee_id,
        "employee_name":  req.employee_name,
        "department":     req.department,
        "travel_type":    req.travel_type,
        "travel_class":   req.travel_class,
        "travel_from":    req.travel_from,
        "travel_to":      req.travel_to,
        "departure_date": req.departure_date,
        "return_date":    req.return_date,
        "purpose":        req.purpose,
        "estimated_cost": req.estimated_cost,
        "pax":            req.pax,
        "messages":       [],
    }

    # Run in background thread — graph will pause at first interrupt or END
    import asyncio
    loop = asyncio.get_running_loop()
    loop.run_in_executor(_executor, _invoke_graph, initial_state, run_id)

    return {"run_id": run_id, "status": "started"}


@router.get("/travel/runs/{run_id}", response_model=RunStatusResponse)
async def get_run_status(run_id: str):
    """
    Poll run progress.  Includes current node, audit log, and any pending approval.
    """
    config = {"configurable": {"thread_id": run_id}}

    try:
        snapshot = travel_graph.get_state(config)
    except Exception as exc:
        raise HTTPException(status_code=404, detail=f"Run not found: {exc}")

    if not snapshot or not snapshot.values:
        raise HTTPException(status_code=404, detail="Run not found.")

    state = snapshot.values

    # Check if there's a pending human approval for this run
    pending_approvals = get_pending_approvals()
    pending = next(
        (a for a in pending_approvals if a.get("run_id") == run_id),
        None,
    )

    # Determine status from graph state
    is_interrupted = bool(snapshot.next)  # nodes still to execute
    if state.get("error"):
        status = "failed"
    elif is_interrupted:
        status = "waiting_for_human"
    elif state.get("current_node") == "update_register":
        status = "completed"
    else:
        status = "running"

    return RunStatusResponse(
        run_id           = run_id,
        current_node     = state.get("current_node", ""),
        status           = status,
        error            = state.get("error", ""),
        messages         = state.get("messages") or [],
        pending_approval = pending,
    )


@router.get("/approvals")
async def list_pending_approvals(role: str | None = None):
    """
    List pending human approvals.
    Pass ?role=hr | ?role=management | ?role=admin to filter.
    """
    approvals = get_pending_approvals(requested_from=role)
    return {"approvals": approvals, "count": len(approvals)}


@router.get("/approvals/{approval_id}")
async def get_approval_detail(approval_id: str):
    """Get a single approval request by ID."""
    approval = get_approval(approval_id)
    if not approval:
        raise HTTPException(status_code=404, detail="Approval not found.")
    return approval


@router.post("/approvals/{approval_id}/decide")
async def submit_approval_decision(
    approval_id: str,
    body: ApprovalDecision,
):
    """
    Submit HR / Admin / Management decision and resume the paused graph.

    decision field values:
      HR/Admin:   'approved' | 'rejected'
      Management: 'online'   | '<agency_id>' | 'rejected'
    """
    approval = get_approval(approval_id)
    if not approval:
        raise HTTPException(status_code=404, detail="Approval not found.")
    if approval.get("decision") != "pending":
        raise HTTPException(status_code=409, detail="Approval already decided.")

    run_id = approval["run_id"]

    # Persist decision in DB
    record_approval_decision(
        approval_id   = approval_id,
        decision      = body.decision,
        decision_by   = "portal_user",
        decision_note = body.reason or body.note,
    )

    # Resume payload mirrors what node_hr_override / node_management_decision expect
    resume_payload = {
        "decision": body.decision,
        "reason":   body.reason,
        "note":     body.note,
    }

    # Resume graph in background thread
    import asyncio
    loop = asyncio.get_running_loop()
    loop.run_in_executor(_executor, _resume_graph, run_id, resume_payload)

    return {
        "approval_id": approval_id,
        "run_id":      run_id,
        "decision":    body.decision,
        "status":      "resumed",
    }
