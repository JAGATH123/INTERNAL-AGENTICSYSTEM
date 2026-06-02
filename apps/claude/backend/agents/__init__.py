"""
agents/__init__.py
───────────────────
LOF Internal Platform — Multi-Agent System

Architecture: every platform MODULE has sub-module agents.
Each agent exists to save specific manpower and time by automating
eligibility checks, validation, and routing that currently require humans.

MODULE          SUB-MODULE AGENT              STATUS   PHASE
──────────────────────────────────────────────────────────────
hr            / travel       (Travel Desk)     LIVE     1
hr            / leave        (Leave Mgmt)      stub     2
finance       / invoice      (Invoice Proc.)   stub     3
finance       / expense      (Expense Claim)   stub     3
qc            / inspection   (QC Inspection)   stub     4
timesheet     / attendance   (Attendance)      stub     5
syncflow      / crm          (CRM Intel.)      stub     6
feedback      / analysis     (Session Anal.)   stub     7
"""

# Import all agents — each file's module-level code self-registers the agent
from .travel.agent    import TravelDeskAgent        # noqa: F401
from .hr.agent        import LeaveManagementAgent   # noqa: F401
from .finance.agent   import (                      # noqa: F401
    InvoiceProcessingAgent, ExpenseClaimAgent
)
from .qc.agent        import QCInspectionAgent      # noqa: F401
from .timesheet.agent import AttendanceAgent        # noqa: F401
from .syncflow.agent  import CRMIntelligenceAgent   # noqa: F401
from .feedback.agent  import SessionAnalysisAgent   # noqa: F401

# Expose platform singletons
from .registry     import registry                  # noqa: F401
from .orchestrator import orchestrator              # noqa: F401
