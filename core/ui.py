from __future__ import annotations

import itertools
import os
from pathlib import Path
import shutil
import sys
import threading
import time
from types import TracebackType
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple, Type

_readline: Optional[Any] = None
try:
    import readline as _imported_readline

    _readline = _imported_readline
except ImportError:
    pass

_termios: Optional[Any] = None
_tty: Optional[Any] = None
try:
    import termios as _imported_termios
    import tty as _imported_tty

    _termios = _imported_termios
    _tty = _imported_tty
except ImportError:
    pass

RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
REVERSE = "\033[7m"
CYAN = "\033[36m"
BRIGHT_CYAN = "\033[96m"
BLUE = "\033[94m"
YELLOW = "\033[93m"
GREEN = "\033[92m"
RED = "\033[91m"
WHITE = "\033[97m"
GRAY = "\033[90m"

FALCON_LOGO = r"""
     /\      /\
    /  \____/  \      Z S S F A L C O N
   /  ( o  o )  \     Your Intelligence. Your Terminal.
  /____\    /____\    Free  |  Private  |  Lightweight
      /  /\  \
     /__/  \__\
""".strip("\n")

MenuItem = Tuple[str, str, str]  # (command_key, usage_label, description)
MenuCategory = Tuple[str, Sequence[MenuItem]]

_COMMAND_GROUPS: Sequence[Tuple[str, Tuple[str, ...]]] = (
    ("Setup & Navigation", ("setup", "menu", "help", "ai-status", "clear", "exit")),
    ("Free AI & Files", ("ask <prompt>", "ask-file <path>", "chat")),
    ("Conversation History", ("history [id]", "resume <id>", "delete-history <id|all>")),
    ("Persistent Memory", ("remember <note>", "memories", "forget <id|all>")),
    ("Users & Info", ("add-user", "list-users", "about", "hello")),
)


def is_interactive_tty() -> bool:
    """Return True when stdout is a real terminal and colors are allowed."""
    return sys.stdout.isatty() and not bool(os.getenv("NO_COLOR"))


def supports_color() -> bool:
    """Return True when ANSI colors should be emitted on stdout."""
    return is_interactive_tty()


def style(text: str, *codes: str) -> str:
    """Wrap text with ANSI escape codes only when stdout supports color."""
    if not codes or not supports_color():
        return text
    return f"{''.join(codes)}{text}{RESET}"


def terminal_width(default: int = 76) -> int:
    """Return a clamped terminal width suitable for clean boxes and rules."""
    cols = shutil.get_terminal_size((default, 24)).columns
    return max(56, min(cols - 2, 92))


def render_banner(model: str, app_version: str) -> str:
    """Build the startup banner with the Falcon logo and quick-start hints."""
    width = terminal_width()
    border = "+" + "-" * (width - 2) + "+"
    logo_lines = FALCON_LOGO.splitlines()
    styled_logo = "\n".join(
        style(line, BOLD, BRIGHT_CYAN if idx < 3 else CYAN)
        for idx, line in enumerate(logo_lines)
    )
    meta = f"v{app_version}  |  Free Model: {model}  |  OpenRouter (:free only)"
    hints = "Commands: 'menu' (arrow nav)  |  'help'  |  'setup'  |  'ask <question>'  |  'chat'"
    return (
        f"\n{style(border, GRAY)}\n"
        f"{styled_logo}\n"
        f"{style(meta, DIM, WHITE)}\n"
        f"{style(hints, DIM, CYAN)}\n"
        f"{style(border, GRAY)}\n"
    )


def print_section(title: str, subtitle: str = "") -> None:
    """Print a styled section header."""
    rule = "-" * min(terminal_width(), 64)
    print(f"\n{style(title, BOLD, BRIGHT_CYAN)}")
    if subtitle:
        print(style(subtitle, DIM, GRAY))
    print(style(rule, GRAY))


def print_success(text: str) -> None:
    """Print a success line with a check indicator."""
    prefix = style("✔", BOLD, GREEN) if supports_color() else ""
    print(f"{prefix} {style(text, GREEN)}".lstrip())


def print_warning(text: str) -> None:
    """Print a warning line."""
    prefix = style("!", BOLD, YELLOW) if supports_color() else ""
    print(f"{prefix} {style(text, YELLOW)}".lstrip())


def print_error(text: str) -> None:
    """Print an error line."""
    prefix = style("✖", BOLD, RED) if supports_color() else ""
    print(f"{prefix} {style(text, RED)}".lstrip())


def print_grouped_help(commands: Iterable[Tuple[str, str]]) -> None:
    """Display available CLI commands organized into clean visual groups."""
    entry_map: Dict[str, str] = dict(commands)
    width = max((len(name) for name in entry_map), default=12)
    seen: set[str] = set()

    print(f"\n{style('Available Commands:', BOLD, BRIGHT_CYAN)}")
    for group_title, group_keys in _COMMAND_GROUPS:
        group_entries = [
            (key, entry_map[key]) for key in group_keys if key in entry_map
        ]
        if not group_entries:
            continue
        print(f"\n  {style(group_title, BOLD, YELLOW)}")
        for name, description in group_entries:
            seen.add(name)
            cmd_col = style(name.ljust(width), BOLD, GREEN)
            print(f"    {cmd_col} - {style(description, WHITE)}")

    remaining = [(name, desc) for name, desc in entry_map.items() if name not in seen]
    if remaining:
        print(f"\n  {style('Other', BOLD, YELLOW)}")
        for name, description in remaining:
            cmd_col = style(name.ljust(width), BOLD, GREEN)
            print(f"    {cmd_col} - {style(description, WHITE)}")

    tip = "Tip: Use ↑/↓ for command history, ←/→ to edit, Tab to autocomplete, or 'menu' to browse."
    print(f"\n{style(tip, DIM, CYAN)}\n")


class Spinner:
    """Lightweight animated terminal spinner active only in interactive TTYs."""

    _FRAMES = ("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏")

    def __init__(self, message: str = "Thinking...") -> None:
        self.message = message
        self._stop_event = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def _spin(self) -> None:
        frames = itertools.cycle(self._FRAMES)
        while not self._stop_event.is_set():
            frame = style(next(frames), BOLD, BRIGHT_CYAN)
            msg = style(self.message, DIM, WHITE)
            sys.stdout.write(f"\r{frame} {msg}")
            sys.stdout.flush()
            time.sleep(0.09)

    def __enter__(self) -> "Spinner":
        if is_interactive_tty():
            self._thread = threading.Thread(target=self._spin, daemon=True)
            self._thread.start()
        return self

    def __exit__(
        self,
        _exc_type: Optional[Type[BaseException]],
        _exc_val: Optional[BaseException],
        _exc_tb: Optional[TracebackType],
    ) -> None:
        if self._thread is not None:
            self._stop_event.set()
            self._thread.join(timeout=0.5)
            clear_len = len(self.message) + 8
            sys.stdout.write("\r" + (" " * clear_len) + "\r")
            sys.stdout.flush()


def configure_readline(
    commands: Sequence[str],
    history_file: Optional[Path] = None,
) -> Optional[Path]:
    """Enable arrow-key line editing, history, and Tab completion when interactive."""
    if _readline is None or not sys.stdin.isatty():
        return None

    unique_commands = sorted({cmd.strip() for cmd in commands if cmd.strip()})

    def _completer(text: str, state: int) -> Optional[str]:
        matches = [cmd for cmd in unique_commands if cmd.startswith(text.lower())]
        return matches[state] if state < len(matches) else None

    _readline.set_completer(_completer)
    _readline.set_completer_delims(" \t\n")
    _readline.set_history_length(200)

    doc = (_readline.__doc__ or "").lower()
    if "libedit" in doc:
        _readline.parse_and_bind("bind ^I rl_complete")
    else:
        _readline.parse_and_bind("tab: complete")

    if history_file is not None:
        try:
            history_file.parent.mkdir(parents=True, exist_ok=True)
            if history_file.exists():
                _readline.read_history_file(str(history_file))
        except OSError:
            pass
    return history_file


def save_readline_history(history_file: Optional[Path]) -> None:
    """Persist readline command history safely on exit."""
    if _readline is None or history_file is None or not sys.stdin.isatty():
        return
    try:
        history_file.parent.mkdir(parents=True, exist_ok=True)
        _readline.write_history_file(str(history_file))
    except OSError:
        pass


def parse_key_sequence(sequence: str) -> str:
    """Translate raw terminal key sequence into a normalized navigation key."""
    if sequence in ("\x1b[A", "\x1bOA"):
        return "UP"
    if sequence in ("\x1b[B", "\x1bOB"):
        return "DOWN"
    if sequence in ("\x1b[C", "\x1bOC"):
        return "RIGHT"
    if sequence in ("\x1b[D", "\x1bOD"):
        return "LEFT"
    if sequence in ("\r", "\n"):
        return "ENTER"
    if sequence == "\t":
        return "TAB"
    if sequence in ("q", "Q", "\x1b", "\x03"):
        return "QUIT"
    if sequence in ("k", "K"):
        return "UP"
    if sequence in ("j", "J"):
        return "DOWN"
    if sequence in ("l", "L"):
        return "RIGHT"
    if sequence in ("h", "H"):
        return "LEFT"
    return ""


def _read_raw_key() -> str:
    """Read a single keypress (including multi-byte arrow escape sequences)."""
    ch = sys.stdin.read(1)
    if ch == "\x1b":
        second = sys.stdin.read(1)
        if second in ("[", "O"):
            third = sys.stdin.read(1)
            return parse_key_sequence(ch + second + third)
        return "QUIT"
    return parse_key_sequence(ch)


def _render_menu_frame(
    categories: Sequence[MenuCategory],
    cat_idx: int,
    item_idx: int,
) -> str:
    """Render the arrow-navigable command palette frame."""
    width = terminal_width()
    border = style("+" + "-" * (width - 2) + "+", GRAY)
    lines: List[str] = [
        "\033[2J\033[H",
        border,
        style("  ZSSFALCON COMMAND NAVIGATOR", BOLD, BRIGHT_CYAN),
        border,
    ]

    tabs: List[str] = []
    for idx, (cat_title, _items) in enumerate(categories):
        if idx == cat_idx:
            tabs.append(style(f" [ {cat_title} ] ", BOLD, REVERSE, BRIGHT_CYAN))
        else:
            tabs.append(style(f"   {cat_title}   ", DIM, WHITE))
    lines.append("  " + " ".join(tabs))
    lines.append(style("  " + "-" * (width - 4), GRAY))

    _title, items = categories[cat_idx]
    cmd_col_width = max((len(usage) for _key, usage, _desc in items), default=14)
    for idx, (_key, usage, desc) in enumerate(items):
        padded = usage.ljust(cmd_col_width)
        if idx == item_idx:
            pointer = style("❯", BOLD, YELLOW)
            label = style(f" {padded} ", BOLD, REVERSE, GREEN)
            info = style(desc, BOLD, WHITE)
            lines.append(f"  {pointer}{label}  {info}")
        else:
            lines.append(f"    {style(padded, CYAN)}  {style(desc, DIM, WHITE)}")

    lines.append(style("  " + "-" * (width - 4), GRAY))
    lines.append(
        style(
            "  ←/→ Switch Section  |  ↑/↓ Select Command  |  Enter Run  |  q/Esc Back",
            DIM,
            CYAN,
        )
    )
    lines.append(border)
    return "\n".join(lines) + "\n"


def run_interactive_menu(
    categories: Sequence[MenuCategory],
    on_select: Callable[[str], bool],
) -> None:
    """Open an interactive arrow-key command menu if running in a POSIX TTY."""
    if (
        not categories
        or _termios is None
        or _tty is None
        or not sys.stdin.isatty()
        or not sys.stdout.isatty()
    ):
        flattened = [
            (usage, desc)
            for _cat_title, items in categories
            for _key, usage, desc in items
        ]
        print_grouped_help(flattened)
        return

    cat_idx = 0
    item_idx = 0
    fd = sys.stdin.fileno()
    old_settings = _termios.tcgetattr(fd)
    selected_command: Optional[str] = None

    try:
        _tty.setcbreak(fd)
        while True:
            sys.stdout.write(_render_menu_frame(categories, cat_idx, item_idx))
            sys.stdout.flush()

            action = _read_raw_key()
            current_items = categories[cat_idx][1]

            if action in ("RIGHT", "TAB"):
                cat_idx = (cat_idx + 1) % len(categories)
                item_idx = 0
            elif action == "LEFT":
                cat_idx = (cat_idx - 1) % len(categories)
                item_idx = 0
            elif action == "DOWN" and current_items:
                item_idx = (item_idx + 1) % len(current_items)
            elif action == "UP" and current_items:
                item_idx = (item_idx - 1) % len(current_items)
            elif action == "ENTER" and current_items:
                selected_command = current_items[item_idx][0]
                break
            elif action == "QUIT":
                break
    finally:
        _termios.tcsetattr(fd, _termios.TCSADRAIN, old_settings)
        sys.stdout.write("\033[2J\033[H")
        sys.stdout.flush()

    if selected_command is not None:
        print(style(f"Running '{selected_command}'...\n", DIM, CYAN))
        on_select(selected_command)
