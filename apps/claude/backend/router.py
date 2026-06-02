"""
LOF Claude AI — API routes
Restricted/unrestricted tiers controlled by AppPermission.
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from typing import Literal

from auth.service import get_current_user
from .claude_client import chat, TIER_CONFIG, is_claude_available
from .agents.travel.router import router as travel_router

# Boot the full multi-agent platform (registers all agents into the registry)
from .agents import registry, orchestrator  # noqa: F401 — side-effect import

router = APIRouter(prefix="/claude", tags=["claude"])
router.include_router(travel_router)


# ── Agent Registry endpoint ───────────────────────────────────────────────────

@router.get("/agents/registry", tags=["agents"])
async def get_agent_registry():
    """
    Returns the full platform agent hierarchy grouped by parent module.
    Used by the Agent Dashboard to show all modules and their sub-agents.
    """
    return {
        "platform":      registry.summary(),          # grouped by parent_module
        "flat":          registry.list_all(),         # flat list with all metadata
        "total":         len(registry),
        "live":          len(registry.live_agents()),
        "stub":          len(registry.stub_agents()),
        "claude_active": is_claude_available(),
        "modules":       registry.list(),
    }


class Message(BaseModel):
    role:    Literal["user", "assistant"]
    content: str

class ChatRequest(BaseModel):
    messages: list[Message]
    tier:     Literal["restricted", "unrestricted"] = "restricted"

class ChatResponse(BaseModel):
    reply: str
    model: str
    tier:  str


@router.post("/chat", response_model=ChatResponse)
async def claude_chat(
    req: ChatRequest,
    current_user = Depends(get_current_user),
):
    """
    Chat with Claude.
    - restricted  → Haiku, 500 tokens  (all users with claude app access)
    - unrestricted → Sonnet, 4096 tokens (admin or unrestricted permission)
    """
    # Only admins can use unrestricted tier
    if req.tier == "unrestricted" and current_user.role != "admin":
        raise HTTPException(status_code=403, detail="Unrestricted tier requires admin role.")

    messages = [{"role": m.role, "content": m.content} for m in req.messages]

    try:
        reply = chat(messages, tier=req.tier)
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    config = TIER_CONFIG[req.tier]
    return ChatResponse(reply=reply, model=config["model"], tier=req.tier)


@router.get("/tiers")
async def get_tiers(current_user = Depends(get_current_user)):
    """Return which tiers the current user can access."""
    tiers = ["restricted"]
    if current_user.role == "admin":
        tiers.append("unrestricted")
    return {"tiers": tiers}
