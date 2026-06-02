"""
agents/finance/agent.py
────────────────────────
Finance Module — sub-module agents

Sub-modules:
  invoice/   ← Invoice Processing Agent (Phase 3)
  expense/   ← Expense Claim Agent (Phase 3)

The InvoiceProcessingAgent automatically matches travel bookings
to agency invoices, validates amounts, and schedules payments —
eliminating the manual accounts reconciliation done today.
"""
from __future__ import annotations
import uuid
from datetime import datetime
from ..base_agent import BaseAgent
from ..registry import registry
from ..db import create_agent_run, update_run_status, save_run_result, get_conn


class InvoiceProcessingAgent(BaseAgent):
    """
    Matches travel bookings → agency invoices, validates amounts,
    flags discrepancies, and schedules payment — no accounts team manual work.
    """

    @property
    def name(self) -> str:
        return "Invoice Processing Agent"

    @property
    def parent_module(self) -> str:
        return "finance"

    @property
    def module(self) -> str:
        return "finance_invoice"

    @property
    def description(self) -> str:
        return (
            "Automatically matches agency invoices to travel bookings, "
            "validates amounts against quotes, flags discrepancies, and "
            "schedules payments within agreed credit terms."
        )

    @property
    def manpower_impact(self) -> list[str]:
        return [
            "Accounts executive: manually matching invoices to booking records (~45 min/invoice)",
            "Finance manager: validating invoice amount vs. approved quote (~20 min/invoice)",
            "Admin: tracking payment due dates in spreadsheet (~10 min/invoice)",
            "Accounts: chasing agencies for missing invoices (~variable, often 1-2 hrs/month)",
            "Finance team: preparing payment schedule report (~2 hrs/month)",
        ]

    @property
    def version(self) -> str:
        return "0.1.0"

    @property
    def status(self) -> str:
        return "stub"   # Full graph in Phase 3

    @property
    def supported_actions(self) -> list[str]:
        return ["process_invoice", "validate_amount", "check_payment_due", "get_spend_summary"]

    def start(self, payload: dict, triggered_by: str = "system") -> str:
        run_id = str(uuid.uuid4())
        parent_run_id = payload.pop("_parent_run_id", None) or None
        action = payload.pop("_action", "process_invoice")
        create_agent_run(run_id=run_id, agent_type="invoice_processing",
                         triggered_by=triggered_by,
                         metadata={**payload, "_action": action},
                         module=self.module, parent_run_id=parent_run_id)
        result = self._dispatch(action, payload)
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

    def _dispatch(self, action: str, payload: dict) -> dict:
        if action == "validate_amount":
            return self._validate_amount(payload)
        if action == "get_spend_summary":
            return self._get_spend_summary(payload)
        # process_invoice and check_payment_due — Phase 3 graph
        return {"action": action, "status": "queued",
                "message": "Finance Agent Phase 3 — full graph coming soon."}

    def _validate_amount(self, payload: dict) -> dict:
        """Cross-check invoice amount against approved agency quote."""
        invoice_amount = float(payload.get("invoice_amount", 0))
        approved_amount = float(payload.get("approved_amount", 0))
        tolerance = 0.05  # 5% tolerance for taxes/fees
        discrepancy = abs(invoice_amount - approved_amount)
        within_tolerance = discrepancy <= approved_amount * tolerance
        return {
            "valid":             within_tolerance,
            "invoice_amount":    invoice_amount,
            "approved_amount":   approved_amount,
            "discrepancy":       discrepancy,
            "within_tolerance":  within_tolerance,
        }

    def _get_spend_summary(self, payload: dict) -> dict:
        """Month-to-date travel spend by department."""
        try:
            now = datetime.now()
            with get_conn() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        """SELECT department,
                                  COUNT(*) as trips,
                                  COALESCE(SUM(total_cost), 0) as total_spend
                           FROM agents.travel_register
                           WHERE EXTRACT(YEAR FROM created_at)  = %s
                             AND EXTRACT(MONTH FROM created_at) = %s
                             AND status != 'cancelled'
                           GROUP BY department
                           ORDER BY total_spend DESC""",
                        (now.year, now.month),
                    )
                    rows = cur.fetchall()
            return {
                "month":    f"{now.year}-{now.month:02d}",
                "summary":  [dict(r) for r in rows],
            }
        except Exception as e:
            return {"error": str(e)}


class ExpenseClaimAgent(BaseAgent):
    """
    Validates employee expense claims against receipts and policy —
    no finance team member needs to manually review each claim.
    """

    @property
    def name(self) -> str:
        return "Expense Claim Agent"

    @property
    def parent_module(self) -> str:
        return "finance"

    @property
    def module(self) -> str:
        return "finance_expense"

    @property
    def description(self) -> str:
        return (
            "Validates expense claims against receipts, policy limits, and "
            "approved budgets. Flags out-of-policy claims and routes approved "
            "ones for payment — without manual finance team review."
        )

    @property
    def manpower_impact(self) -> list[str]:
        return [
            "Finance executive: manually reviewing each expense claim (~30 min/claim)",
            "Manager: checking if claim is within policy limits (~15 min/claim)",
            "Accounts: chasing missing receipts from employees (~variable)",
            "Finance team: monthly expense report compilation (~3 hrs/month)",
        ]

    @property
    def version(self) -> str:
        return "0.1.0"

    @property
    def status(self) -> str:
        return "stub"

    @property
    def supported_actions(self) -> list[str]:
        return ["validate_claim", "check_receipt", "approve_claim"]

    def start(self, payload: dict, triggered_by: str = "system") -> str:
        run_id = str(uuid.uuid4())
        parent_run_id = payload.pop("_parent_run_id", None) or None
        create_agent_run(run_id=run_id, agent_type="expense_claim",
                         triggered_by=triggered_by, metadata=payload,
                         module=self.module, parent_run_id=parent_run_id)
        result = {"status": "queued", "message": "Expense Claim Agent — Phase 3"}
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


# ── Auto-register both ────────────────────────────────────────────────────────
registry.register(InvoiceProcessingAgent())
registry.register(ExpenseClaimAgent())
