from __future__ import annotations

from pathlib import Path
import re
from typing import List, Optional, Sequence, Set, Tuple

from database.memory import (
    MemoryEntry,
    MemoryRecord,
    add_memory,
    clear_memories,
    delete_memory,
    get_memories,
    get_memory_entries,
    touch_memories,
)

_TOKEN_RE = re.compile(r"[a-z0-9]{2,}")
_STOP_WORDS: Set[str] = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "can",
    "do",
    "for",
    "from",
    "how",
    "in",
    "is",
    "it",
    "me",
    "my",
    "of",
    "on",
    "or",
    "please",
    "that",
    "the",
    "this",
    "to",
    "what",
    "when",
    "where",
    "who",
    "why",
    "with",
    "you",
    "your",
}


def _extract_keywords(text: str) -> Set[str]:
    return {
        tok
        for tok in _TOKEN_RE.findall(text.lower())
        if tok not in _STOP_WORDS
    }


class MemoryService:
    """User-controlled memory management with relevance-scored retrieval."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = db_path

    def remember(self, content: str, scope: str = "global") -> int:
        """Persist a memory under the requested isolation scope."""
        return add_memory(content, db_path=self.db_path, scope=scope)

    def list_all(self, limit: int = 50, scope: Optional[str] = None) -> List[MemoryRecord]:
        """List saved memories, optionally filtered by scope."""
        return get_memories(limit=limit, db_path=self.db_path, scope=scope)

    def forget(self, memory_id: int) -> bool:
        """Delete a single memory by ID."""
        return delete_memory(memory_id, db_path=self.db_path)

    def clear(self, scope: Optional[str] = None) -> int:
        """Delete all memories (or all within a given scope)."""
        return clear_memories(db_path=self.db_path, scope=scope)

    def retrieve_relevant(
        self,
        query: str = "",
        max_items: int = 10,
        max_chars: int = 2000,
        scope: Optional[str] = None,
    ) -> List[MemoryEntry]:
        """Retrieve the most relevant memories within character and count budgets."""
        entries = get_memory_entries(limit=200, db_path=self.db_path, scope=scope)
        if not entries:
            return []

        query_tokens = _extract_keywords(query)
        target_scope = scope.strip().lower() if scope else None

        scored: List[Tuple[int, int, MemoryEntry]] = []
        for entry in entries:
            mem_tokens = _extract_keywords(entry.content)
            overlap = len(query_tokens & mem_tokens)
            score = overlap * 10
            if target_scope and entry.scope == target_scope:
                score += 3
            elif entry.scope == "global":
                score += 1
            scored.append((score, entry.memory_id, entry))

        # Higher relevance score first; break ties toward newer entries, then return chronological
        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)

        selected: List[MemoryEntry] = []
        used_chars = 0
        for _score, _mid, entry in scored:
            if len(selected) >= max_items:
                break
            entry_len = len(entry.content) + 4
            if selected and used_chars + entry_len > max_chars:
                continue
            selected.append(entry)
            used_chars += entry_len

        selected.sort(key=lambda item: item.memory_id)
        touch_memories([item.memory_id for item in selected], db_path=self.db_path)
        return selected
