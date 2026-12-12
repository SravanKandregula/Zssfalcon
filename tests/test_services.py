from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import List

from core.ai.types import ChatMessage
from core.services.conversation_service import ConversationService, estimate_tokens
from core.services.memory_service import MemoryService
from database.db import initialize_database


class TestServices(unittest.TestCase):
    """Tests for MemoryService relevance/isolation and ConversationService budgeting."""

    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "services.db"
        initialize_database(self.db_path)
        self.memory_service = MemoryService(db_path=self.db_path)
        self.conv_service = ConversationService(db_path=self.db_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_memory_relevance_scoring_finds_matching_entry_beyond_first_ten(self) -> None:
        for i in range(1, 13):
            self.memory_service.remember(f"Generic filler note number {i}")
        target_id = self.memory_service.remember("User deploys FastAPI services using Docker")

        retrieved = self.memory_service.retrieve_relevant(
            query="How should I deploy FastAPI in Docker?",
            max_items=3,
        )
        retrieved_ids = [entry.memory_id for entry in retrieved]
        self.assertIn(target_id, retrieved_ids)

    def test_memory_scope_isolation(self) -> None:
        self.memory_service.remember("Work API endpoint is internal", scope="work")
        self.memory_service.remember("Personal hobby is photography", scope="personal")
        self.memory_service.remember("Prefers concise answers", scope="global")

        work_only = self.memory_service.retrieve_relevant(query="hobby", scope="work")
        self.assertEqual([e.scope for e in work_only], ["work"])
        self.assertNotIn("photography", " ".join(e.content for e in work_only))

        personal_only = self.memory_service.list_all(scope="personal")
        self.assertEqual(len(personal_only), 1)
        self.assertIn("photography", personal_only[0][1])

        self.assertEqual(self.memory_service.clear(scope="work"), 1)
        self.assertEqual(len(self.memory_service.list_all(scope="personal")), 1)

    def test_conversation_token_budget_trims_oldest_messages(self) -> None:
        messages: List[ChatMessage] = [
            {"role": "user", "content": "Old message one " + ("x" * 200)},
            {"role": "assistant", "content": "Old reply one " + ("y" * 200)},
            {"role": "user", "content": "Recent question"},
            {"role": "assistant", "content": "Recent answer"},
        ]
        # Each 216-char message is ~58 tokens; tight budget keeps only newest turns
        trimmed = self.conv_service.trim_messages_to_budget(
            messages,
            max_tokens=40,
            system_prompt="System prompt",
        )
        self.assertEqual(
            [m["content"] for m in trimmed],
            ["Recent question", "Recent answer"],
        )
        self.assertGreater(estimate_tokens("Hello world"), 0)


if __name__ == "__main__":
    unittest.main()
