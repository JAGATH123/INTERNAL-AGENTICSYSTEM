"""
agents/syncflow/agent.py
─────────────────────────
SyncFlow Module — CRM Intelligence Agent (Phase 6)

Replaces manual lead scoring, pipeline health reviews, and stale deal
follow-ups that sales managers currently do in spreadsheets.
Claude AI analyses deal progression and flags at-risk opportunities.
"""
from __future__ import annotations
import uuid
from ..base_agent import BaseAgent
from ..registry import registry
from ..db import create_agent_run, update_run_status, save_run_result


class CRMIntelligenceAgent(BaseAgent):

    @property
    def name(self) -> str:
        return "CRM Intelligence Agent"

    @property
    def parent_module(self) -> str:
        return "syncflow"

    @property
    def module(self) -> str:
        return "syncflow_crm"

    @property
    def description(self) -> str:
        return (
            "Scores leads, flags stale deals, analyses pipeline health, and "
            "generates weekly sales reports using Claude AI — replacing manual "
            "CRM review sessions and spreadsheet-based tracking."
        )

    @property
    def manpower_impact(self) -> list[str]:
        return [
            "Sales manager: weekly manual pipeline review (~3 hrs/week)",
            "Sales exec: manually scoring and prioritising leads (~1 hr/day)",
            "Manager: identifying stale deals in spreadsheets (~2 hrs/week)",
            "Admin: compiling weekly sales report from CRM data (~2 hrs/week)",
            "Sales team: manual follow-up scheduling for cold leads (~variable)",
        ]

    @property
    def version(self) -> str:
        return "0.1.0"

    @property
    def status(self) -> str:
        return "stub"

    @property
    def supported_actions(self) -> list[str]:
        return ["score_lead", "pipeline_health_check", "flag_stale_deals",
                "generate_sales_report", "suggest_followup"]

    def start(self, payload: dict, triggered_by: str = "system") -> str:
        run_id = str(uuid.uuid4())
        parent_run_id = payload.pop("_parent_run_id", None) or None
        create_agent_run(run_id=run_id, agent_type="crm_intelligence",
                         triggered_by=triggered_by, metadata=payload,
                         module=self.module, parent_run_id=parent_run_id)
        result = {"status": "queued", "message": "CRM Intelligence Agent — Phase 6"}
        save_run_result(run_id, result)
        update_run_status(run_id, "completed")
        return run_id

    def get_status(self, run_id: str) -> dict:
        from ..db import get_run_result
        data = get_run_result(run_id)
        return {"run_id": run_id, "module": self.module,
                "status": data.get("status", "unknown") if data else "not_found",
                "result": data.get("result", {}) if data else {}, "messages": []}

    def resume(self, run_id: str, payload: dict) -> dict:
        return self.get_status(run_id)


registry.register(CRMIntelligenceAgent())
