from __future__ import annotations

from typing import Iterator, Optional, Protocol, Sequence

from core.ai.types import AIResponse, ChatMessage, DEFAULT_SYSTEM_PROMPT, StreamChunk


class AIProvider(Protocol):
    """Provider abstraction for OpenRouter (primary) and optional local models."""

    @property
    def provider_name(self) -> str: ...

    @property
    def active_model(self) -> str: ...

    def chat(
        self,
        messages: Sequence[ChatMessage],
        model: Optional[str] = None,
        system_prompt: Optional[str] = DEFAULT_SYSTEM_PROMPT,
    ) -> AIResponse: ...

    def stream_chat(
        self,
        messages: Sequence[ChatMessage],
        model: Optional[str] = None,
        system_prompt: Optional[str] = DEFAULT_SYSTEM_PROMPT,
    ) -> Iterator[StreamChunk]: ...
