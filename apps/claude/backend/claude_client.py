"""
LOF Claude AI — Anthropic SDK client
Handles restricted (Haiku) and unrestricted (Sonnet) model tiers.
"""

import os
import anthropic

_client = None

def get_client() -> anthropic.Anthropic:
    global _client
    if _client is None:
        api_key = os.getenv("ANTHROPIC_API_KEY")
        if not api_key:
            raise RuntimeError("ANTHROPIC_API_KEY environment variable is not set.")
        _client = anthropic.Anthropic(api_key=api_key)
    return _client


TIER_CONFIG = {
    "restricted": {
        "model":      "claude-haiku-4-5",
        "max_tokens": 500,
        "system":     "You are a helpful assistant for LOF internal use. Answer concisely.",
    },
    "unrestricted": {
        "model":      "claude-sonnet-4-5",
        "max_tokens": 4096,
        "system":     "You are a powerful assistant for LOF internal use. You have full capabilities.",
    },
}


def chat(messages: list[dict], tier: str = "restricted") -> str:
    """
    Send messages to Claude and return the response text.
    tier: "restricted" | "unrestricted"
    """
    config = TIER_CONFIG.get(tier, TIER_CONFIG["restricted"])
    client = get_client()

    response = client.messages.create(
        model=config["model"],
        max_tokens=config["max_tokens"],
        system=config["system"],
        messages=messages,
    )
    return response.content[0].text


def agent_call(
    prompt: str,
    system: str,
    model: str = "claude-sonnet-4-5",
    max_tokens: int = 1024,
) -> str:
    """
    Direct Claude call for agent decision nodes.
    Accepts a custom system prompt and user prompt string.
    Uses Sonnet by default — agent decisions need quality, not speed.
    Raises RuntimeError if ANTHROPIC_API_KEY is not set.
    """
    client = get_client()
    response = client.messages.create(
        model=model,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": prompt}],
    )
    return response.content[0].text


def is_claude_available() -> bool:
    """Returns True if ANTHROPIC_API_KEY is configured."""
    return bool(os.getenv("ANTHROPIC_API_KEY"))
