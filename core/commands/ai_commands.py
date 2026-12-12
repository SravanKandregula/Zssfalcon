from __future__ import annotations

import getpass
from typing import List, Optional

from config import settings
from core.ai.openrouter import (
    AIError,
    AIResponse,
    ChatMessage,
    DEFAULT_SYSTEM_PROMPT,
    OpenRouterClient,
    is_free_model,
)
from core.logger import get_logger
from core.ui import (
    BRIGHT_CYAN,
    BOLD,
    CYAN,
    DIM,
    GRAY,
    GREEN,
    Spinner,
    VIOLET,
    WHITE,
    YELLOW,
    format_ai_response,
    print_error,
    print_section,
    print_success,
    print_warning,
    style,
)
from database.db import DatabaseError
from database.history import (
    add_message,
    clear_all_conversations,
    conversation_exists,
    create_conversation,
    delete_conversation,
    get_conversation_messages,
    get_conversations,
)
from database.memory import get_memories

logger = get_logger("commands.ai")

MAX_SESSION_MESSAGES = 20
MAX_MEMORIES_IN_PROMPT = 10
_CHAT_EXIT_COMMANDS = {"exit", "quit", "/exit", "back"}


def _build_system_prompt() -> str:
    """Build the system prompt, optionally appending user-saved local memories."""
    if not settings.MEMORY_ENABLED:
        return DEFAULT_SYSTEM_PROMPT

    try:
        memories = get_memories(limit=MAX_MEMORIES_IN_PROMPT)
    except DatabaseError as exc:
        logger.warning("Could not load persistent memories for prompt: %s", exc)
        return DEFAULT_SYSTEM_PROMPT

    if not memories:
        return DEFAULT_SYSTEM_PROMPT

    notes = "\n".join(f"- {content}" for _mem_id, content, _created in memories)
    return (
        f"{DEFAULT_SYSTEM_PROMPT}\n\n"
        "User-saved persistent memory (explicitly provided by the user):\n"
        f"{notes}"
    )


def _send_and_display(
    client: OpenRouterClient,
    messages: List[ChatMessage],
) -> Optional[AIResponse]:
    """Send messages to OpenRouter, print the reply, and append assistant turn."""
    try:
        with Spinner(f"Thinking ({client.model})..."):
            response = client.chat(messages, system_prompt=_build_system_prompt())
    except AIError as exc:
        print()
        print_error(f"AI Error: {exc}")
        print()
        return None

    header = style(f"ZSSFALCON ({response.model}):", BOLD, VIOLET)
    formatted_body = format_ai_response(response.content)
    print(f"\n{header}\n{formatted_body}\n")
    if response.truncated:
        print_warning(
            "[Limit exceeded notice: Output was truncated at the free model's "
            "response limit. Ask ZSSFALCON to continue or break the task into smaller parts.]\n"
        )
    messages.append({"role": "assistant", "content": response.content})
    return response


def _persist_turn(
    conversation_id: Optional[int],
    user_text: str,
    response: AIResponse,
) -> Optional[int]:
    """Persist a completed user/assistant turn in SQLite, creating a conversation if needed."""
    try:
        target_id = (
            create_conversation(user_text)
            if conversation_id is None
            else conversation_id
        )
        add_message(target_id, "user", user_text)
        add_message(target_id, "assistant", response.content, model=response.model)
        return target_id
    except DatabaseError as exc:
        print(f"[History warning: Could not save conversation locally ({exc}).]")
        logger.error("Failed to persist conversation turn: %s", exc)
        return conversation_id


def ask_ai(prompt: str = "") -> None:
    """Send a single natural-language question to the free OpenRouter model."""
    cleaned_prompt = prompt.strip()
    if not cleaned_prompt:
        try:
            cleaned_prompt = input("Ask Zssfalcon: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nPrompt cancelled.")
            logger.info("AI prompt cancelled by input interrupt")
            return

    if not cleaned_prompt:
        print("Prompt cannot be empty.")
        return

    client = OpenRouterClient()
    messages: List[ChatMessage] = [{"role": "user", "content": cleaned_prompt}]
    response = _send_and_display(client, messages)
    if response is not None:
        _persist_turn(None, cleaned_prompt, response)


def _run_chat_loop(
    client: OpenRouterClient,
    initial_prompt: str = "",
    conversation_id: Optional[int] = None,
    initial_history: Optional[List[ChatMessage]] = None,
) -> None:
    """Execute the interactive multi-turn AI chat loop with local persistence."""
    history: List[ChatMessage] = list(initial_history or [])
    active_conversation_id = conversation_id

    pending = initial_prompt.strip()
    while True:
        if pending:
            user_text = pending
            pending = ""
        else:
            try:
                user_text = input("you > ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nLeaving AI chat.")
                logger.info("Exited AI chat via input interrupt")
                break

        if not user_text:
            continue

        lowered = user_text.lower()
        if lowered in _CHAT_EXIT_COMMANDS:
            print("Leaving AI chat.")
            break
        if lowered == "/clear":
            history.clear()
            active_conversation_id = None
            print("Chat context cleared (next message starts a new saved conversation).\n")
            continue
        if lowered == "/help":
            print(
                "Chat commands: /clear (new conversation), /help (show help), "
                "exit/back (leave chat)\n"
            )
            continue

        history.append({"role": "user", "content": user_text})
        if len(history) > MAX_SESSION_MESSAGES:
            history = history[-MAX_SESSION_MESSAGES:]

        response = _send_and_display(client, history)
        if response is None:
            history.pop()
            continue

        active_conversation_id = _persist_turn(
            active_conversation_id,
            user_text,
            response,
        )


def _validate_ready_client() -> Optional[OpenRouterClient]:
    """Build and validate OpenRouterClient for interactive chat."""
    client = OpenRouterClient()
    if not is_free_model(client.model):
        print(
            f"\nAI Error: Model '{client.model}' is blocked by ZSSFALCON's free-only policy. "
            "Set OPENROUTER_MODEL=openrouter/free or a ':free' model.\n"
        )
        return None
    if not client.api_key:
        print(
            "\nAI Error: OPENROUTER_API_KEY is not configured. "
            "Add it to your .env file or environment variables to start chat.\n"
        )
        return None
    return client


def chat_session(initial_prompt: str = "") -> None:
    """Start a new persistent multi-turn AI chat session."""
    client = _validate_ready_client()
    if client is None:
        return

    print(
        f"\nEntering AI Chat (free model: {client.model}).\n"
        "Type 'exit' or 'back' to return, '/clear' to start a fresh thread, '/help' for options.\n"
    )
    _run_chat_loop(client, initial_prompt=initial_prompt)


def _parse_positive_int(raw_value: str) -> Optional[int]:
    try:
        parsed = int(raw_value.strip())
    except ValueError:
        return None
    return parsed if parsed > 0 else None


def show_history(raw_id: str = "") -> None:
    """List saved local conversations or inspect a specific conversation by ID."""
    target = raw_id.strip()
    if not target:
        try:
            conversations = get_conversations()
        except DatabaseError as exc:
            print(f"Error: Could not load conversation history ({exc}).")
            return

        if not conversations:
            print_warning("No saved conversations yet.")
            return

        print_section("Saved Conversations:", "Use 'history <id>' to read or 'resume <id>' to continue.")
        for conv_id, title, created_at, msg_count in conversations:
            id_col = style(f"ID: {conv_id}", BOLD, GREEN)
            meta = style(f"Messages: {msg_count} | Created: {created_at}", DIM, GRAY)
            print(f"{id_col} | {meta} | {style(title, WHITE)}")
        print()
        return

    conv_id = _parse_positive_int(target)
    if conv_id is None:
        print_warning("Invalid conversation ID. Usage: history [conversation_id]")
        return

    try:
        if not conversation_exists(conv_id):
            print_warning(f"Conversation #{conv_id} not found.")
            return
        rows = get_conversation_messages(conv_id)
    except DatabaseError as exc:
        print_error(f"Error: Could not load conversation #{conv_id} ({exc}).")
        return

    if not rows:
        print_warning(f"Conversation #{conv_id} has no messages.")
        return

    print_section(f"Conversation #{conv_id}")
    for _msg_id, role, content, model, created_at in rows:
        speaker_label = "YOU" if role == "user" else f"ZSSFALCON ({model or 'free'})"
        speaker_color = YELLOW if role == "user" else BRIGHT_CYAN
        print(f"{style(f'[{created_at}]', DIM, GRAY)} {style(speaker_label + ':', BOLD, speaker_color)}\n{content}\n")


def resume_chat(raw_id: str = "") -> None:
    """Load an existing local conversation and continue it in AI chat mode."""
    target = raw_id.strip()
    if not target:
        try:
            target = input("Enter conversation ID to resume: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nResume cancelled.")
            return
    if not target:
        print("Usage: resume <conversation_id>")
        return

    conv_id = _parse_positive_int(target)
    if conv_id is None:
        print_warning("Invalid conversation ID. Usage: resume <conversation_id>")
        return

    try:
        if not conversation_exists(conv_id):
            print_warning(f"Conversation #{conv_id} not found.")
            return
        rows = get_conversation_messages(conv_id)
    except DatabaseError as exc:
        print_error(f"Error: Could not resume conversation #{conv_id} ({exc}).")
        return

    client = _validate_ready_client()
    if client is None:
        return

    loaded_history: List[ChatMessage] = [
        {"role": role, "content": content}
        for _msg_id, role, content, _model, _created_at in rows
    ][-MAX_SESSION_MESSAGES:]

    resume_title = style(f"Resuming Conversation #{conv_id}", BOLD, BRIGHT_CYAN)
    resume_hint = style(
        "Type 'exit' or 'back' to return, '/clear' to start a fresh thread, '/help' for options.",
        DIM,
        CYAN,
    )
    print(
        f"\n{resume_title} "
        f"({len(loaded_history)} message(s) in context, free model: {style(client.model, GREEN)}).\n"
        f"{resume_hint}\n"
    )
    _run_chat_loop(
        client,
        conversation_id=conv_id,
        initial_history=loaded_history,
    )


def delete_history(raw_target: str = "") -> None:
    """Delete a specific local conversation by ID or all conversations with confirmation."""
    target = raw_target.strip()
    if not target:
        try:
            target = input("Enter conversation ID to delete (or 'all'): ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nDeletion cancelled.")
            return
    if not target:
        print("Usage: delete-history <conversation_id|all>")
        return

    if target.lower() == "all":
        try:
            confirm = input("Delete ALL saved conversations? (yes/no): ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print("\nDeletion cancelled.")
            return
        if confirm != "yes":
            print("Deletion cancelled.")
            return
        try:
            removed = clear_all_conversations()
            print_success(f"Deleted {removed} conversation(s).")
        except DatabaseError as exc:
            print_error(f"Error: Could not clear conversation history ({exc}).")
        return

    conv_id = _parse_positive_int(target)
    if conv_id is None:
        print_warning("Invalid conversation ID. Usage: delete-history <conversation_id|all>")
        return

    try:
        if delete_conversation(conv_id):
            print_success(f"Conversation #{conv_id} deleted.")
        else:
            print_warning(f"Conversation #{conv_id} not found.")
    except DatabaseError as exc:
        print_error(f"Error: Could not delete conversation #{conv_id} ({exc}).")


def setup_assistant() -> None:
    """Interactively configure the free OpenRouter API key and model in .env."""
    print_section("ZSSFALCON Setup", "Get a free API key at https://openrouter.ai/ (no paid models will ever be used).")
    print(
        f"Config file : {settings.ENV_FILE}\n"
        f"Database    : {settings.DB_PATH}\n"
    )
    try:
        entered_key = getpass.getpass(
            "Enter OpenRouter API key (hidden; press Enter to keep existing): "
        ).strip()
        entered_model = input(
            f"Enter free model [{settings.OPENROUTER_MODEL}]: "
        ).strip()
    except (EOFError, KeyboardInterrupt):
        print("\nSetup cancelled.")
        logger.info("Interactive setup cancelled by input interrupt")
        return

    final_key = entered_key or settings.OPENROUTER_API_KEY
    final_model = entered_model or settings.OPENROUTER_MODEL

    if not is_free_model(final_model):
        print_error(
            f"Setup blocked: '{final_model}' is not a free model. "
            "Use 'openrouter/free' or a model ending with ':free'."
        )
        return

    if not final_key:
        print_warning("Setup incomplete: No API key provided.")
        return

    try:
        saved_path = settings.save_ai_settings(final_key, final_model)
    except OSError as exc:
        print_error(f"Error: Could not write configuration file ({exc}).")
        logger.error("Failed to save configuration in setup: %s", exc)
        return

    logger.info("Updated assistant configuration at %s", saved_path.name)
    print()
    print_success(f"Configuration saved to {saved_path} (permissions 0600).")
    print(f"Active free model: {style(settings.OPENROUTER_MODEL, BOLD, GREEN)}")
    print("You can now run 'ask <question>' or 'chat'.\n")


def show_ai_status() -> None:
    """Display active AI model, free-policy status, and key configuration state."""
    model = settings.OPENROUTER_MODEL
    policy_status = (
        style("Allowed (free-only policy verified)", GREEN)
        if is_free_model(model)
        else style("Blocked (non-free model; switch to openrouter/free or ':free')", YELLOW)
    )
    key_status = (
        style("Configured", GREEN)
        if settings.OPENROUTER_API_KEY
        else style("Not set (run 'setup')", YELLOW)
    )
    if settings.MEMORY_ENABLED:
        try:
            mem_count = len(get_memories())
            memory_status = style(f"Enabled ({mem_count} saved)", GREEN)
        except DatabaseError:
            memory_status = style("Enabled (unavailable)", YELLOW)
    else:
        memory_status = style("Disabled", DIM, GRAY)
    print_section("AI Assistant Status")
    print(
        f"Provider    : OpenRouter\n"
        f"Model       : {style(model, BOLD, BRIGHT_CYAN)}\n"
        f"Free Policy : {policy_status}\n"
        f"API Key     : {key_status}\n"
        f"Memory      : {memory_status}\n"
        f"Config File : {settings.ENV_FILE}\n"
        f"Max Input   : {settings.OPENROUTER_MAX_INPUT_CHARS} chars\n"
        f"Timeout     : {settings.OPENROUTER_TIMEOUT}s\n"
    )
