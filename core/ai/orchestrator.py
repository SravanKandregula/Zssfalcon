from __future__ import annotations

from typing import Callable, List, Optional, Sequence

from config import settings
from core.ai.ollama_provider import OllamaProvider
from core.ai.openrouter import OpenRouterProvider
from core.ai.provider import AIProvider
from core.ai.types import AIResponse, ChatMessage, DEFAULT_SYSTEM_PROMPT, TaskLimitExceededError
from core.logger import get_logger
from core.services.conversation_service import ConversationService
from core.services.file_service import LoadedTextFile
from core.services.memory_service import MemoryService
from database.db import DatabaseError
from database.preferences import get_preferences

logger = get_logger("ai.orchestrator")

StreamCallback = Callable[[str, str], None]


def build_provider() -> AIProvider:
    """Instantiate the configured AI provider (OpenRouter primary, Ollama optional)."""
    if settings.AI_PROVIDER == "ollama":
        return OllamaProvider()
    return OpenRouterProvider()


class AIOrchestrator:
    """Coordinates personalization, relevant memory, token budgeting, and AI execution."""

    def __init__(
        self,
        provider: Optional[AIProvider] = None,
        memory_service: Optional[MemoryService] = None,
        conversation_service: Optional[ConversationService] = None,
    ) -> None:
        self.provider = provider if provider is not None else build_provider()
        self.memory_service = memory_service if memory_service is not None else MemoryService()
        self.conversation_service = (
            conversation_service if conversation_service is not None else ConversationService()
        )

    def build_system_prompt(self, query: str = "", scope: Optional[str] = None) -> str:
        """Assemble personalized system prompt with relevance-scored memories."""
        sections: List[str] = [DEFAULT_SYSTEM_PROMPT]

        try:
            prefs = get_preferences(self.conversation_service.db_path)
        except DatabaseError as exc:
            logger.warning("Could not load personalization preferences: %s", exc)
            prefs = {}

        preferred_name = prefs.get("preferred_name", "").strip()
        response_style = prefs.get("response_style", "").strip()
        focus_area = prefs.get("focus_area", "").strip()

        personal_lines: List[str] = []
        if preferred_name:
            personal_lines.append(f"- User's name: {preferred_name}")
        if response_style:
            personal_lines.append(f"- Preferred response style: {response_style}")
        if focus_area:
            personal_lines.append(f"- Primary focus: {focus_area}")
        if personal_lines:
            sections.append("User personalization:\n" + "\n".join(personal_lines))

        if settings.MEMORY_ENABLED:
            try:
                memories = self.memory_service.retrieve_relevant(
                    query=query,
                    max_items=10,
                    max_chars=2000,
                    scope=scope,
                )
            except DatabaseError as exc:
                logger.warning("Could not load persistent memories for prompt: %s", exc)
                memories = []

            if memories:
                notes = "\n".join(f"- {entry.content}" for entry in memories)
                sections.append(
                    "User-saved persistent memory (explicitly provided by the user):\n"
                    f"{notes}"
                )

        return "\n\n".join(sections)

    def generate_reply(
        self,
        messages: Sequence[ChatMessage],
        query: str = "",
        stream: Optional[bool] = None,
        on_chunk: Optional[StreamCallback] = None,
        scope: Optional[str] = None,
    ) -> AIResponse:
        """Trim context to token budget and execute buffered or streamed completion."""
        system_prompt = self.build_system_prompt(query=query, scope=scope)
        windowed = self.conversation_service.trim_messages_to_budget(
            messages,
            max_tokens=settings.MAX_CONTEXT_TOKENS,
            system_prompt=system_prompt,
        )

        use_stream = (
            settings.OPENROUTER_STREAM if stream is None else stream
        ) and on_chunk is not None

        if not use_stream:
            return self.provider.chat(windowed, system_prompt=system_prompt)

        parts: List[str] = []
        used_model = self.provider.active_model
        truncated = False
        for chunk in self.provider.stream_chat(windowed, system_prompt=system_prompt):
            used_model = chunk.model
            if chunk.truncated:
                truncated = True
            if chunk.delta:
                parts.append(chunk.delta)
                if on_chunk is not None:
                    on_chunk(chunk.delta, used_model)

        full_text = "".join(parts).strip()
        if not full_text:
            raise TaskLimitExceededError("Received empty response from AI stream.")
        return AIResponse(
            content=full_text,
            model=used_model,
            truncated=truncated,
            provider=self.provider.provider_name,
        )

    def analyze_file(
        self,
        loaded: LoadedTextFile,
        question: str,
        max_chunks: int = 5,
        stream: Optional[bool] = None,
        on_chunk: Optional[StreamCallback] = None,
    ) -> AIResponse:
        """Analyze a single-chunk or multi-chunk file cleanly within free limits."""
        if len(loaded.chunks) > max_chunks:
            raise TaskLimitExceededError(
                f"Limit exceeded: '{loaded.name}' requires {len(loaded.chunks)} chunks "
                f"(max allowed is {max_chunks}). Please share a smaller excerpt."
            )

        if len(loaded.chunks) == 1:
            prompt = (
                f"File: {loaded.name}\n"
                f"Question: {question}\n\n"
                f"--- FILE CONTENT ---\n{loaded.chunks[0]}\n--- END FILE CONTENT ---"
            )
            return self.generate_reply(
                [{"role": "user", "content": prompt}],
                query=question,
                stream=stream,
                on_chunk=on_chunk,
            )

        chunk_notes: List[str] = []
        total = len(loaded.chunks)
        for idx, chunk in enumerate(loaded.chunks, 1):
            chunk_prompt = (
                f"File: {loaded.name} (part {idx}/{total})\n"
                f"Question: {question}\n"
                "Extract key facts from this section relevant to the question concisely.\n\n"
                f"--- CHUNK {idx}/{total} ---\n{chunk}\n--- END CHUNK ---"
            )
            part_resp = self.generate_reply(
                [{"role": "user", "content": chunk_prompt}],
                query=question,
                stream=False,
            )
            chunk_notes.append(f"[Part {idx}/{total}]\n{part_resp.content}")

        synthesis_prompt = (
            f"File: {loaded.name}\n"
            f"Question: {question}\n\n"
            "Synthesize a clear, unified final answer from these section notes:\n\n"
            + "\n\n".join(chunk_notes)
        )
        return self.generate_reply(
            [{"role": "user", "content": synthesis_prompt}],
            query=question,
            stream=stream,
            on_chunk=on_chunk,
        )
