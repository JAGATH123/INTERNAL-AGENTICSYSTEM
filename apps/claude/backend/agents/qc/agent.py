"""
agents/qc/agent.py
───────────────────
QC Module — Quality Inspection Agent (Phase 4)

Replaces manual QC inspection reporting and defect classification.
Claude AI classifies defect type, severity, and root cause from
inspection notes — no QC engineer spending hours on report writing.
"""
from __future__ import annotations
import uuid
from ..base_agent import BaseAgent
from ..registry import registry
from ..db import create_agent_run, update_run_status, save_run_result


class QCInspectionAgent(BaseAgent):

    @property
    def name(self) -> str:
        return "QC Inspection Agent"

    @property
    def parent_module(self) -> str:
        return "qc"

    @property
    def module(self) -> str:
        return "qc_inspection"

    @property
    def description(self) -> str:
        return (
            "Classifies defects using Claude AI from inspection notes, "
            "generates structured QC reports, routes critical defects for "
            "immediate escalation — without manual report writing."
        )

    @property
    def manpower_impact(self) -> list[str]:
        return [
            "QC engineer: writing inspection report from field notes (~1.5 hrs/inspection)",
            "QC manager: manually classifying defect type and severity (~30 min/defect)",
            "Admin: compiling weekly defect trend report (~3 hrs/week)",
            "QC team: chasing responsible departments for corrective action (~variable)",
            "Manager: determining escalation priority manually (~15 min/defect)",
        ]

    @property
    def version(self) -> str:
        return "0.1.0"

    @property
    def status(self) -> str:
        return "stub"

    @property
    def supported_actions(self) -> list[str]:
        return ["run_inspection", "classify_defect", "generate_qc_report", "escalate_defect"]

    def start(self, payload: dict, triggered_by: str = "system") -> str:
        run_id = str(uuid.uuid4())
        parent_run_id = payload.pop("_parent_run_id", None) or None
        create_agent_run(run_id=run_id, agent_type="qc_inspection",
                         triggered_by=triggered_by, metadata=payload,
                         module=self.module, parent_run_id=parent_run_id)
        result = {"status": "queued", "message": "QC Inspection Agent — Phase 4"}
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


registry.register(QCInspectionAgent())
