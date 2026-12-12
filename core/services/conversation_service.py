from __future__ import annotations

from pathlib import Path
from typing import List, Optional, Sequence

from core.ai.types import AIResponse, ChatMessage
from database.history import (
    ConversationSummary,
    MessageRecord,
    add_message,
    clear_all_conversations,
    conversation_exists,
    create_conversation,
    delete_conversation,
    get_conversation_messages,
    get_conversations,
)


def estimate_tokens(text: str) -> int:
    """Approximate token count (~4 characters per token, minimum 1 for non-empty)."""
    cleaned = text.strip()
    if not cleaned:
        return 0
    return max(1, (len(cleaned) + 3) // 4)


class ConversationService:
    """Token-aware conversation windowing and local SQLite persistence."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = db_path

    def trim_messages_to_budget(
        self,
        messages: Sequence[ChatMessage],
        max_tokens: int,
        system_prompt: str = "",
        max_messages: int = 20,
    ) -> List[ChatMessage]:
        """Keep the newest conversation turns fitting inside the token/turn budget."""
        if not messages:
            return []

        system_tokens = estimate_tokens(system_prompt)
        remaining = max(0, max_tokens - system_tokens)

        selected_reversed: List[ChatMessage] = []
        for idx, msg in enumerate(reversed(messages)):
            if len(selected_reversed) >= max_messages:
                break
            msg_tokens = estimate_tokens(msg["content"]) + 4
            if idx > 0 and msg_tokens > remaining:
                break
            selected_reversed.append({"role": msg["role"], "content": msg["content"]})
            remaining = max(0, remaining - msg_tokens)

        selected_reversed.reverse()
        return selected_reversed

    def list_conversations(self, limit: int = 20) -> List[ConversationSummary]:
        """List saved conversations ordered newest first."""
        return get_conversations(limit=limit, db_path=self.db_path)

    def latest_conversation_id(self) -> Optional[int]:
        """Return the most recent conversation ID, or None if no history exists."""
        recent = get_conversations(limit=1, db_path=self.db_path)
        return int(recent[0][0]) if recent else None

    def exists(self, conversation_id: int) -> bool:
        """Return True if the given conversation ID exists."""
        return conversation_exists(conversation_id, db_path=self.db_path)

    def get_messages(self, conversation_id: int) -> List[MessageRecord]:
        """Return full persisted message rows for a conversation."""
        return get_conversation_messages(conversation_id, db_path=self.db_path)

    def load_context(
        self,
        conversation_id: int,
        max_tokens: int = 4000,
        max_messages: int = 20,
    ) -> Optional[List[ChatMessage]]:
        """Load saved messages trimmed to fit the context token budget."""
        if not self.exists(conversation_id):
            return None
        rows = self.get_messages(conversation_id)
        as_messages: List[ChatMessage] = [
            {"role": role, "content": content}
            for _msg_id, role, content, _model, _created_at in rows
        ]
        return self.trim_messages_to_budget(
            as_messages,
            max_tokens=max_tokens,
            max_messages=max_messages,
        )

    def persist_turn(
        self,
        conversation_id: Optional[int],
        user_text: str,
        response: AIResponse,
    ) -> int:
        """Create conversation if needed and persist both user and assistant messages."""
        target_id = (
            create_conversation(
                user_text,
                db_path=self.db_path,
                provider=response.provider,
            )
            if conversation_id is None
            else conversation_id
        )
        add_message(
            target_id,
            "user",
            user_text,
            db_path=self.db_path,
            token_estimate=estimate_tokens(user_text),
        )
        add_message(
            target_id,
            "assistant",
            response.content,
            model=response.model,
            db_path=self.db_path,
            token_estimate=estimate_tokens(response.content),
        )
        return target_id

    def delete(self, conversation_id: int) -> bool:
        """Delete a single conversation by ID."""
        return delete_conversation(conversation_id, db_path=self.db_path)

    def clear_all(self) -> int:
        """Delete all saved conversations."""
        return clear_all_conversations(db_path=self.db_path)
