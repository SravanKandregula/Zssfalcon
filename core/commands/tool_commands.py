from __future__ import annotations

from config import settings
from core.logger import get_logger
from core.tools import ToolExecutionError, build_default_tool_registry
from core.ui import (
    BRIGHT_CYAN,
    BOLD,
    DIM,
    GRAY,
    WHITE,
    YELLOW,
    print_error,
    print_section,
    print_warning,
    style,
)

logger = get_logger("commands.tools")


def _confirm_tool(prompt: str) -> bool:
    try:
        answer = input(f"{prompt} [y/N]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        return False
    return answer in {"y", "yes"}


def list_tools() -> None:
    """Display all allowlisted local tools and their permission levels."""
    registry = build_default_tool_registry()
    print_section("Available Local Tools", "Use 'run-tool <name> [arg]' or '/tool <name> [arg]' in chat.")
    for spec in registry.list_tools():
        badge = style(f"[{spec.permission}]", DIM, YELLOW if spec.permission == "confirm_required" else GRAY)
        print(f"  {style(spec.name.ljust(12), BOLD, BRIGHT_CYAN)} {badge}  {style(spec.description, WHITE)}")
    print()


def run_tool_command(raw_args: str = "") -> None:
    """Execute an allowlisted local tool safely."""
    if not settings.TOOLS_ENABLED:
        print_warning("Local tools are disabled (TOOLS_ENABLED=false).")
        return

    cleaned = raw_args.strip()
    if not cleaned:
        try:
            cleaned = input("Enter tool name (and optional argument): ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nTool execution cancelled.")
            return
    if not cleaned:
        print("Usage: run-tool <name> [argument]")
        return

    parts = cleaned.split(maxsplit=1)
    tool_name = parts[0]
    tool_arg = parts[1].strip() if len(parts) > 1 else ""

    registry = build_default_tool_registry()
    try:
        output = registry.execute(tool_name, tool_arg, confirm_fn=_confirm_tool)
    except ToolExecutionError as exc:
        print_error(str(exc))
        return

    print(f"\n{style(f'Tool ({tool_name}):', BOLD, BRIGHT_CYAN)}\n{output}\n")
