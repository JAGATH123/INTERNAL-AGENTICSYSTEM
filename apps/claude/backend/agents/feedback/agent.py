"""
agents/feedback/agent.py
─────────────────────────
Feedback Module — Session Analysis Agent (Phase 7)

Replaces manual session report writing and emotion data analysis.
Claude AI reads FER emotion captures + star ratings and generates
trainer feedback reports — no trainer spends hours writing summaries.
"""
from __future__ import annotations
import uuid
from ..base_agent import BaseAgent
from ..registry import registry
from ..db import create_agent_run, update_run_status, save_run_result


class SessionAnalysisAgent(BaseAgent):

    @property
    def name(self) -> str:
        return "Session Analysis Agent"

    @property
    def parent_module(self) -> str:
        return "feedback"

    @property
    def module(self) -> str:
        return "feedback_analysis"

    @property
    def description(self) -> str:
        return (
            "Analyses student emotion data and star ratings after each session, "
            "generates trainer feedback reports, flags disengagement patterns, "
            "and surfaces improvement recommendations — powered by Claude AI."
        )

    @property
    def manpower_impact(self) -> list[str]:
        return [
            "Trainer: manually reviewing emotion capture data after each session (~45 min/session)",
            "Training manager: compiling monthly trainer performance report (~4 hrs/month)",
            "Admin: aggregating star ratings across sessions in spreadsheet (~2 hrs/month)",
            "Manager: identifying disengaged students without data patterns (~variable)",
            "HR: reviewing trainer effectiveness without structured analysis (~1 hr/quarter/trainer)",
        ]

    @property
    def version(self) -> str:
        return "0.1.0"

    @property
    def status(self) -> str:
        return "stub"

    @property
    def supported_actions(self) -> list[str]:
        return ["analyze_session", "flag_trainer", "generate_workshop_report",
                "detect_disengagement", "get_trainer_score"]

    def start(self, payload: dict, triggered_by: str = "system") -> str:
        run_id = str(uuid.uuid4())
        parent_run_id = payload.pop("_parent_run_id", None) or None
        create_agent_run(run_id=run_id, agent_type="session_analysis",
                         triggered_by=triggered_by, metadata=payload,
                         module=self.module, parent_run_id=parent_run_id)
        result = {"status": "queued", "message": "Session Analysis Agent — Phase 7"}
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


registry.register(SessionAnalysisAgent())
