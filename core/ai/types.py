from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, TypedDict

DEFAULT_SYSTEM_PROMPT = (
    "You are ZSSFALCON, a helpful, concise, and clear personal AI assistant "
    "running inside the user's terminal."
)


class AIError(Exception):
    """Base exception for ZSSFALCON AI client errors."""


class PaidModelBlockedError(AIError):
    """Raised when a configured or requested model is not explicitly free."""


class MissingAPIKeyError(AIError):
    """Raised when a required provider API key is not configured."""


class LimitExceededError(AIError):
    """Base exception when task size, timeout, or free credits/limits are exceeded."""


class QuotaExceededError(LimitExceededError):
    """Raised when free credits, quota, or rate limits are exhausted."""


class TaskLimitExceededError(LimitExceededError):
    """Raised when a prompt/context is too large or exceeds request time limits."""


class AIRequestError(AIError):
    """Raised when a provider API request fails or returns invalid data."""


@dataclass(frozen=True)
class AIResponse:
    """Normalized response returned by an AIProvider."""

    content: str
    model: str
    truncated: bool = False
    provider: str = "openrouter"


@dataclass(frozen=True)
class StreamChunk:
    """Incremental chunk yielded during streaming AI responses."""

    delta: str
    model: str
    done: bool = False
    truncated: bool = False


ChatRole = Literal["system", "user", "assistant"]


class ChatMessage(TypedDict):
    """Typed message payload for AI chat completions."""

    role: ChatRole
    content: str


def is_free_model(model: str) -> bool:
    """Return True only for OpenRouter's free router or ':free' model IDs."""
    cleaned = model.strip() if isinstance(model, str) else ""
    return cleaned == "openrouter/free" or cleaned.endswith(":free")
