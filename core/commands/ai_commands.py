from __future__ import annotations

import getpass
from typing import List, Optional, Tuple

from config import settings
from core.ai.openrouter import (
    AIError,
    AIResponse,
    ChatMessage,
    DEFAULT_SYSTEM_PROMPT,
    OpenRouterClient,
    is_free_model,
)
from core.commands.memory_commands import forget_memory, list_memories, remember_note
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
from database.preferences import get_preferences, reset_preferences, set_preference

logger = get_logger("commands.ai")

MAX_SESSION_MESSAGES = 20
MAX_MEMORIES_IN_PROMPT = 10
_CHAT_EXIT_COMMANDS = {"exit", "quit", "/exit", "back"}


def _build_system_prompt() -> str:
    """Build a personalized system prompt using local preferences and saved memories."""
    sections: List[str] = [DEFAULT_SYSTEM_PROMPT]

    try:
        prefs = get_preferences()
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
            memories = get_memories(limit=MAX_MEMORIES_IN_PROMPT)
        except DatabaseError as exc:
            logger.warning("Could not load persistent memories for prompt: %s", exc)
            memories = []

        if memories:
            notes = "\n".join(f"- {content}" for _mem_id, content, _created in memories)
            sections.append(
                "User-saved persistent memory (explicitly provided by the user):\n"
                f"{notes}"
            )

    return "\n\n".join(sections)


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
        print_warning(f"[History warning: Could not save conversation locally ({exc}).]")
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
        print_warning("Prompt cannot be empty.")
        return

    client = OpenRouterClient()
    messages: List[ChatMessage] = [{"role": "user", "content": cleaned_prompt}]
    response = _send_and_display(client, messages)
    if response is not None:
        _persist_turn(None, cleaned_prompt, response)


def _print_chat_help() -> None:
    print(
        f"\n{style('Personal AI Chat Shortcuts:', BOLD, VIOLET)}\n"
        f"  {style('/remember <note>', BOLD, BRIGHT_CYAN)}  - Save a personal memory\n"
        f"  {style('/memories', BOLD, BRIGHT_CYAN)}         - List saved memories\n"
        f"  {style('/forget <id|all>', BOLD, BRIGHT_CYAN)}  - Delete a saved memory\n"
        f"  {style('/file <path>', BOLD, BRIGHT_CYAN)}      - Ask about a local text file\n"
        f"  {style('/history [id]', BOLD, BRIGHT_CYAN)}     - List or inspect saved chats\n"
        f"  {style('/resume <id>', BOLD, BRIGHT_CYAN)}      - Switch into a saved conversation\n"
        f"  {style('/personalize', BOLD, BRIGHT_CYAN)}      - Customize name, style, and focus\n"
        f"  {style('/status', BOLD, BRIGHT_CYAN)}           - Show AI model & personalization status\n"
        f"  {style('/clear', BOLD, BRIGHT_CYAN)} / {style('/new', BOLD, BRIGHT_CYAN)}    - Start a fresh chat thread\n"
        f"  {style('exit', BOLD, BRIGHT_CYAN)} / {style('back', BOLD, BRIGHT_CYAN)}       - Leave chat mode\n"
    )


def _load_resume_context(conv_id: int) -> Optional[List[ChatMessage]]:
    """Load saved messages for a conversation ID, returning None if missing/failed."""
    try:
        if not conversation_exists(conv_id):
            print_warning(f"Conversation #{conv_id} not found.")
            return None
        rows = get_conversation_messages(conv_id)
    except DatabaseError as exc:
        print_error(f"Error: Could not load conversation #{conv_id} ({exc}).")
        return None

    return [
        {"role": role, "content": content}
        for _msg_id, role, content, _model, _created_at in rows
    ][-MAX_SESSION_MESSAGES:]


def _handle_chat_slash_command(
    raw_text: str,
    history: List[ChatMessage],
    active_conversation_id: Optional[int],
) -> Tuple[bool, List[ChatMessage], Optional[int]]:
    """Handle in-chat slash commands; return (handled, history, active_conv_id)."""
    if not raw_text.startswith("/"):
        return (False, history, active_conversation_id)

    parts = raw_text.split(maxsplit=1)
    cmd = parts[0].lower()
    arg = parts[1].strip() if len(parts) > 1 else ""

    if cmd in ("/clear", "/new"):
        history.clear()
        print("Chat context cleared (next message starts a new saved conversation).\n")
        return (True, history, None)
    if cmd == "/help":
        _print_chat_help()
        return (True, history, active_conversation_id)
    if cmd == "/remember":
        remember_note(arg)
        return (True, history, active_conversation_id)
    if cmd == "/memories":
        list_memories()
        return (True, history, active_conversation_id)
    if cmd == "/forget":
        forget_memory(arg)
        return (True, history, active_conversation_id)
    if cmd == "/history":
        show_history(arg)
        return (True, history, active_conversation_id)
    if cmd == "/personalize":
        personalize_assistant(arg)
        return (True, history, active_conversation_id)
    if cmd == "/status":
        show_ai_status()
        return (True, history, active_conversation_id)
    if cmd == "/file":
        from core.commands.file_commands import ask_about_file

        ask_about_file(arg)
        return (True, history, active_conversation_id)
    if cmd == "/resume":
        conv_id = _parse_positive_int(arg)
        if conv_id is None:
            print_warning("Usage: /resume <conversation_id>")
            return (True, history, active_conversation_id)
        loaded = _load_resume_context(conv_id)
        if loaded is None:
            return (True, history, active_conversation_id)
        print_success(f"Switched to Conversation #{conv_id} ({len(loaded)} message(s) loaded).")
        return (True, loaded, conv_id)

    print_warning(f"Unknown chat command '{cmd}'. Type '/help' for chat shortcuts.")
    return (True, history, active_conversation_id)


def _run_chat_loop(
    client: OpenRouterClient,
    initial_prompt: str = "",
    conversation_id: Optional[int] = None,
    initial_history: Optional[List[ChatMessage]] = None,
) -> str:
    """Execute the interactive multi-turn AI chat loop; return exit reason."""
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
                return "exit"

        if not user_text:
            continue

        lowered = user_text.lower()
        if lowered in _CHAT_EXIT_COMMANDS:
            print("Leaving AI chat.")
            return "back" if lowered == "back" else "exit"

        handled, history, active_conversation_id = _handle_chat_slash_command(
            user_text,
            history,
            active_conversation_id,
        )
        if handled:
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
        print_error(
            f"\nAI Error: Model '{client.model}' is blocked by ZSSFALCON's free-only policy. "
            "Set OPENROUTER_MODEL=openrouter/free or a ':free' model.\n"
        )
        return None
    if not client.api_key:
        print_error(
            "\nAI Error: OPENROUTER_API_KEY is not configured. "
            "Run 'setup' or add OPENROUTER_API_KEY to your .env file to start chat.\n"
        )
        return None
    return client


def _print_chat_welcome(client: OpenRouterClient, resumed_id: Optional[int] = None, msg_count: int = 0) -> None:
    """Print a personalized header when entering AI chat mode."""
    try:
        prefs = get_preferences()
    except DatabaseError:
        prefs = {}

    name = prefs.get("preferred_name", "").strip()
    resp_style = prefs.get("response_style", "concise and friendly")
    greeting = f"Welcome back, {name}!" if name else "Personal AI Chat"

    try:
        mem_count = len(get_memories()) if settings.MEMORY_ENABLED else 0
    except DatabaseError:
        mem_count = 0

    if resumed_id is not None:
        title_line = f"Resuming Conversation #{resumed_id} ({msg_count} message(s) in context, free model: {client.model})."
    else:
        title_line = f"{greeting} Entering AI Chat (free model: {client.model})."

    hint_text = (
        "Type '/help' for shortcuts (/remember, /file, /personalize), "
        "'/clear' for new topic, 'exit' to leave."
    )
    print(
        f"\n{style(title_line, BOLD, VIOLET)}\n"
        f"{style(f'Style: {resp_style}  •  Memories: {mem_count} saved', DIM, WHITE)}\n"
        f"{style(hint_text, DIM, CYAN)}\n"
    )


def chat_session_with_reason(initial_prompt: str = "") -> str:
    """Start continuous AI chat (supporting 'chat continue') and return exit reason."""
    client = _validate_ready_client()
    if client is None:
        return "back"

    cleaned = initial_prompt.strip()
    if cleaned.lower() in {"continue", "--continue", "last", "latest"}:
        try:
            recent = get_conversations(limit=1)
        except DatabaseError:
            recent = []
        if recent:
            latest_id = recent[0][0]
            loaded = _load_resume_context(latest_id)
            if loaded is not None:
                _print_chat_welcome(client, resumed_id=latest_id, msg_count=len(loaded))
                return _run_chat_loop(
                    client,
                    conversation_id=latest_id,
                    initial_history=loaded,
                )
        cleaned = ""

    _print_chat_welcome(client)
    return _run_chat_loop(client, initial_prompt=cleaned)


def chat_session(initial_prompt: str = "") -> None:
    """Start a new persistent multi-turn AI chat session (or 'chat continue')."""
    chat_session_with_reason(initial_prompt)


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
            print_error(f"Error: Could not load conversation history ({exc}).")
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

    loaded_history = _load_resume_context(conv_id)
    if loaded_history is None:
        return

    client = _validate_ready_client()
    if client is None:
        return

    _print_chat_welcome(client, resumed_id=conv_id, msg_count=len(loaded_history))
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


def personalize_assistant(raw_arg: str = "") -> None:
    """Customize local AI personalization (name, response style, and focus)."""
    if raw_arg.strip().lower() == "reset":
        try:
            reset_preferences()
            print_success("Personalization preferences reset to defaults.")
        except DatabaseError as exc:
            print_error(f"Error: Could not reset preferences ({exc}).")
        return

    try:
        prefs = get_preferences()
    except DatabaseError as exc:
        print_error(f"Error: Could not load preferences ({exc}).")
        return

    current_name = prefs["preferred_name"]
    current_style = prefs["response_style"]
    current_focus = prefs["focus_area"]

    print_section(
        "Personalize ZSSFALCON",
        "Stored locally in SQLite. Press Enter to keep any current value (or run 'personalize reset').",
    )
    print(
        f"Name           : {current_name or '(not set)'}\n"
        f"Response Style : {current_style}\n"
        f"Primary Focus  : {current_focus}\n"
    )
    try:
        new_name = input(f"Preferred name [{current_name or 'none'}]: ").strip()
        new_style = input(
            f"Response style (e.g., concise, teacher, developer) [{current_style}]: "
        ).strip()
        new_focus = input(f"Primary focus [{current_focus}]: ").strip()
    except (EOFError, KeyboardInterrupt):
        print("\nPersonalization cancelled.")
        return

    try:
        if new_name:
            set_preference("preferred_name", new_name)
        if new_style:
            set_preference("response_style", new_style)
        if new_focus:
            set_preference("focus_area", new_focus)
        updated = get_preferences()
    except (ValueError, DatabaseError) as exc:
        print_error(f"Error: Could not save personalization ({exc}).")
        return

    print()
    print_success("Personalization updated locally.")
    print(
        f"Name           : {updated['preferred_name'] or '(not set)'}\n"
        f"Response Style : {updated['response_style']}\n"
        f"Primary Focus  : {updated['focus_area']}\n"
        f"Tip: Run 'zssfalcon --chat' or 'chat continue' for continuous personal chat.\n"
    )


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
    try:
        prefs = get_preferences()
        user_label = prefs.get("preferred_name") or "(not set)"
        style_label = prefs.get("response_style", "concise and friendly")
    except DatabaseError:
        user_label = "(unavailable)"
        style_label = "concise and friendly"

    print_section("AI Assistant Status")
    print(
        f"Provider    : OpenRouter\n"
        f"Model       : {style(model, BOLD, BRIGHT_CYAN)}\n"
        f"Free Policy : {policy_status}\n"
        f"API Key     : {key_status}\n"
        f"User        : {user_label} ({style_label})\n"
        f"Memory      : {memory_status}\n"
        f"Config File : {settings.ENV_FILE}\n"
        f"Max Input   : {settings.OPENROUTER_MAX_INPUT_CHARS} chars\n"
        f"Timeout     : {settings.OPENROUTER_TIMEOUT}s\n"
    )
