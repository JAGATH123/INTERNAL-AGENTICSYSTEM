"""
agents/registry.py
───────────────────
Global agent registry — hierarchical: parent_module → [sub-module agents]

Usage:
    from apps.claude.backend.agents.registry import registry

    # Register (agents do this themselves at import time)
    registry.register(TravelDeskAgent())

    # Flat lookup
    registry.get("travel")          # → TravelDeskAgent
    registry.get_by_action("check_leave")  # → LeaveAgent

    # Hierarchical view (for dashboard / API)
    registry.by_module()
    # {
    #   "hr":        [TravelDeskAgent, LeaveAgent, ...],
    #   "finance":   [InvoiceAgent, ...],
    #   ...
    # }

    registry.summary()
    # [
    #   { "parent_module": "hr", "agents": [...] },
    #   ...
    # ]
"""
from __future__ import annotations
from collections import defaultdict
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .base_agent import BaseAgent


class AgentRegistry:
    """Singleton that all sub-module agents self-register into."""

    def __init__(self):
        # module slug → agent instance
        self._agents: dict[str, "BaseAgent"] = {}

    # ── Registration ──────────────────────────────────────────────────────────

    def register(self, agent: "BaseAgent") -> None:
        self._agents[agent.module] = agent
        print(f"[registry] {agent.parent_module.upper():>10} / {agent.module:<16} "
              f"| {agent.name!r} v{agent.version} [{agent.status}]")

    # ── Flat lookups ──────────────────────────────────────────────────────────

    def get(self, module: str) -> "BaseAgent | None":
        return self._agents.get(module)

    def get_or_raise(self, module: str) -> "BaseAgent":
        agent = self._agents.get(module)
        if not agent:
            available = ", ".join(self._agents) or "none"
            raise ValueError(
                f"No agent registered for module {module!r}. "
                f"Available: {available}"
            )
        return agent

    def get_by_action(self, action: str) -> "BaseAgent | None":
        for agent in self._agents.values():
            if action in agent.supported_actions:
                return agent
        return None

    # ── Hierarchical views ────────────────────────────────────────────────────

    def by_module(self) -> dict[str, list["BaseAgent"]]:
        """Group agents by parent_module. Returns dict sorted by parent name."""
        grouped: dict[str, list["BaseAgent"]] = defaultdict(list)
        for agent in self._agents.values():
            grouped[agent.parent_module].append(agent)
        return dict(sorted(grouped.items()))

    def summary(self) -> list[dict]:
        """
        Hierarchical summary for the API / Agent Dashboard.
        [
          {
            "parent_module": "hr",
            "agents": [
              { name, module, description, status, manpower_impact, ... },
              ...
            ]
          },
          ...
        ]
        """
        grouped = self.by_module()
        return [
            {
                "parent_module": parent,
                "agents": [a.metadata() for a in agents],
            }
            for parent, agents in grouped.items()
        ]

    def list(self) -> list[str]:
        """Sorted flat list of all registered module slugs."""
        return sorted(self._agents.keys())

    def list_all(self) -> list[dict]:
        """Flat list of all agent metadata dicts."""
        return [a.metadata() for a in self._agents.values()]

    # ── Helpers ───────────────────────────────────────────────────────────────

    def live_agents(self) -> list["BaseAgent"]:
        return [a for a in self._agents.values() if a.status == "live"]

    def stub_agents(self) -> list["BaseAgent"]:
        return [a for a in self._agents.values() if a.status == "stub"]

    def __contains__(self, module: str) -> bool:
        return module in self._agents

    def __len__(self) -> int:
        return len(self._agents)


# ── Global singleton ──────────────────────────────────────────────────────────
registry = AgentRegistry()
