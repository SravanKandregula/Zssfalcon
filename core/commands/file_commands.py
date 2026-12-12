from __future__ import annotations

from config import settings
from core.ai.orchestrator import AIOrchestrator
from core.ai.types import AIError
from core.logger import get_logger
from core.services.conversation_service import ConversationService
from core.services.file_service import FileSecurityError, FileService
from core.ui import (
    BOLD,
    Spinner,
    StreamWriter,
    VIOLET,
    format_ai_response,
    is_interactive_tty,
    print_error,
    print_warning,
    style,
)
from database.db import DatabaseError

logger = get_logger("commands.file")


def ask_about_file(raw_path: str = "") -> None:
    """Explicitly read a user-selected local text file and ask the free AI about it."""
    target_str = raw_path.strip()
    if not target_str:
        try:
            target_str = input("Enter file path: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nFile assistance cancelled.")
            logger.info("File assistance cancelled by input interrupt")
            return

    if not target_str:
        print_warning("File path cannot be empty.")
        return

    file_service = FileService(max_chunks=5)
    max_chars = settings.OPENROUTER_MAX_INPUT_CHARS
    chunk_budget = max(500, min(8000, max_chars - 1500))

    try:
        loaded = file_service.load_text_file(target_str, chunk_chars=chunk_budget)
    except FileNotFoundError as exc:
        print_warning(str(exc))
        return
    except FileSecurityError as exc:
        print_error(str(exc))
        logger.warning("Blocked sensitive file access in ask-file: %s", target_str)
        return
    except UnicodeDecodeError:
        print_warning(f"Unsupported file format: '{target_str}' is not a UTF-8 text file.")
        return
    except (ValueError, OSError) as exc:
        print_warning(str(exc))
        return

    if len(loaded.content) > max_chars and len(loaded.chunks) == 1:
        print_warning(
            f"Limit exceeded: '{loaded.name}' has {len(loaded.content)} characters "
            f"(limit is {max_chars}). Please share a smaller file or excerpt."
        )
        return

    try:
        question = input(
            f"Question about '{loaded.name}' (press Enter to summarize): "
        ).strip()
    except (EOFError, KeyboardInterrupt):
        print("\nFile assistance cancelled.")
        return

    task_instruction = question or f"Please summarize and explain the file '{loaded.name}'."
    orchestrator = AIOrchestrator()
    use_stream = settings.OPENROUTER_STREAM and is_interactive_tty()
    spinner = Spinner(f"Analyzing '{loaded.name}' ({orchestrator.provider.active_model})...")
    writer = StreamWriter(orchestrator.provider.active_model)
    spinner_active = True

    def _on_chunk(delta: str, model: str) -> None:
        nonlocal spinner_active
        if spinner_active:
            spinner.__exit__(None, None, None)
            spinner_active = False
        writer.write_chunk(delta, model)

    spinner.__enter__()
    try:
        response = orchestrator.analyze_file(
            loaded,
            task_instruction,
            max_chunks=file_service.max_chunks,
            stream=use_stream,
            on_chunk=_on_chunk if use_stream else None,
        )
    except KeyboardInterrupt:
        if spinner_active:
            spinner.__exit__(None, None, None)
        print("\n[File analysis interrupted.]\n")
        return
    except AIError as exc:
        if spinner_active:
            spinner.__exit__(None, None, None)
        print()
        print_error(f"AI Error: {exc}")
        print()
        return

    if spinner_active:
        spinner.__exit__(None, None, None)

    if use_stream:
        writer.finish()
    else:
        header = style(f"ZSSFALCON ({response.model}):", BOLD, VIOLET)
        print(f"\n{header}\n{format_ai_response(response.content)}\n")

    if response.truncated:
        print_warning(
            "[Limit exceeded notice: Output was truncated at the free model's "
            "response limit. Ask ZSSFALCON to continue or break the task into smaller parts.]\n"
        )

    history_label = f"[File: {loaded.name}] {task_instruction}"
    try:
        ConversationService().persist_turn(None, history_label, response)
    except DatabaseError as exc:
        print_warning(f"[History warning: Could not save conversation locally ({exc}).]")
