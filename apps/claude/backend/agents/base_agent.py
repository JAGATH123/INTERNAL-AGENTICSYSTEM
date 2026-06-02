"""
agents/base_agent.py
─────────────────────
Abstract base class every LOF sub-module agent must implement.

Design principle
────────────────
Every agent exists for ONE reason: replace manual human work with
automated, Claude-powered validation and routing.

Each agent belongs to a PARENT MODULE (hr, finance, qc, timesheet,
syncflow, feedback) and is a specific SUB-MODULE within it.

Example hierarchy:
    HR Module
      └── Travel Agent      ← replaces travel coordinator + finance team work
      └── Leave Agent       ← replaces HR manually checking leave conflicts
      └── Onboarding Agent  ← replaces admin doing account setup manually

    Finance Module
      └── Invoice Agent     ← replaces accounts team manually matching invoices
      └── Expense Agent     ← replaces finance validating receipts manually

Every agent MUST document:
  1. parent_module  — which platform module it belongs to
  2. manpower_impact — exactly what manual work it eliminates, with time saved
"""
from __future__ import annotations
from abc import ABC, abstractmethod


class BaseAgent(ABC):
    """Standard interface every LOF sub-module agent must implement."""

    # ── Identity ──────────────────────────────────────────────────────────────

    @property
    @abstractmethod
    def name(self) -> str:
        """Human-readable name. e.g. 'Travel Desk Agent'"""

    @property
    @abstractmethod
    def parent_module(self) -> str:
        """
        Top-level platform module this agent belongs to.
        Values: 'hr' | 'finance' | 'qc' | 'timesheet' | 'syncflow' | 'feedback'
        """

    @property
    @abstractmethod
    def module(self) -> str:
        """
        Unique slug for this agent's sub-module. Used as DB key.
        e.g. 'travel', 'leave', 'invoice', 'inspection'
        """

    @property
    @abstractmethod
    def description(self) -> str:
        """One-line description of what this agent automates."""

    @property
    @abstractmethod
    def manpower_impact(self) -> list[str]:
        """
        Explicit list of manual tasks this agent eliminates.
        Each item = one human task replaced, with approximate time saved.
        e.g. ['Travel coordinator: sending RFQ emails (~2 hrs/request)',
               'Finance team: vendor comparison report (~1 hr/request)']
        """

    @property
    def version(self) -> str:
        return "1.0.0"

    @property
    def status(self) -> str:
        """'live' | 'stub' — whether this agent's graph is fully implemented."""
        return "live"

    @property
    def supported_actions(self) -> list[str]:
        """
        Action names callable by OTHER agents through the orchestrator.
        e.g. ['check_leave', 'validate_employee']
        """
        return []

    # ── Lifecycle ─────────────────────────────────────────────────────────────

    @abstractmethod
    def start(self, payload: dict, triggered_by: str = "system") -> str:
        """
        Start a new agent run. Returns the run_id.
        Should spawn work in a background thread — never block.
        """

    @abstractmethod
    def get_status(self, run_id: str) -> dict:
        """
        Return current run status:
        {
            run_id: str,
            module: str,
            current_node: str,
            status: 'running'|'waiting_for_human'|'completed'|'failed',
            error: str,
            messages: list[dict],
            pending_approval: dict | None,
            result: dict | None,
        }
        """

    @abstractmethod
    def resume(self, run_id: str, payload: dict) -> dict:
        """Resume a paused run after human input. Returns updated status."""

    # ── Inter-agent interface ─────────────────────────────────────────────────

    def handle_action(self, action: str, payload: dict,
                      parent_run_id: str | None = None) -> str:
        """
        Called by the Orchestrator when another agent needs this one.
        Returns a run_id. Override for custom per-action routing.
        """
        enriched = {**payload,
                    "_action": action,
                    "_parent_run_id": parent_run_id or ""}
        return self.start(enriched,
                          triggered_by=f"agent:{parent_run_id or 'system'}")

    def metadata(self) -> dict:
        """Full metadata dict — used by registry and dashboard."""
        return {
            "name":             self.name,
            "parent_module":    self.parent_module,
            "module":           self.module,
            "description":      self.description,
            "manpower_impact":  self.manpower_impact,
            "version":          self.version,
            "status":           self.status,
            "supported_actions":self.supported_actions,
        }

    def __repr__(self) -> str:
        return (f"<{self.__class__.__name__} "
                f"module={self.parent_module}/{self.module} "
                f"v{self.version} [{self.status}]>")
