from __future__ import annotations

import importlib
import itertools
import os
from pathlib import Path
import re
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
_msvcrt: Optional[Any] = None
try:
    import termios as _imported_termios
    import tty as _imported_tty

    _termios = _imported_termios
    _tty = _imported_tty
except ImportError:
    pass

try:
    _msvcrt = importlib.import_module("msvcrt")
except ImportError:
    _msvcrt = None

RESET = "\033[0m"
BOLD = "\033[1m"
DIM = "\033[2m"
REVERSE = "\033[7m"
VIOLET = "\033[38;5;141m"
PURPLE = "\033[95m"
CYAN = "\033[36m"
BRIGHT_CYAN = "\033[96m"
BLUE = "\033[94m"
YELLOW = "\033[93m"
GREEN = "\033[92m"
RED = "\033[91m"
WHITE = "\033[97m"
GRAY = "\033[90m"

_ANSI_RE = re.compile(r"\033\[[0-9;]*m")

FALCON_LOGO = r"""
  \  \    /\    /  /    Z S S F A L C O N
   \  \  (oo)  /  /     Your Intelligence. Your Terminal.
    \__\/ >  \/__/      Free  •  Private  •  Lightweight
       /  /\  \
      /__/  \__\
""".strip("\n")

MenuItem = Tuple[str, str, str]  # (command_key, usage_label, description)
MenuCategory = Tuple[str, Sequence[MenuItem]]

_COMMAND_GROUPS: Sequence[Tuple[str, Tuple[str, ...]]] = (
    ("Setup & Navigation", ("setup", "personalize [reset]", "menu", "help", "ai-status", "clear", "exit")),
    ("Free AI & Files", ("chat [continue]", "ask <prompt>", "ask-file <path>")),
    ("Conversation History", ("history [id]", "resume <id>", "delete-history <id|all>")),
    ("Persistent Memory", ("remember <note>", "memories", "forget <id|all>")),
    ("Tools", ("tools", "run-tool <name> [arg]")),
    ("Users & Info", ("add-user", "list-users", "about", "hello")),
)


def is_interactive_tty() -> bool:
    """Return True when stdout is a real terminal and colors are allowed."""
    return sys.stdout.isatty() and not bool(os.getenv("NO_COLOR"))


def supports_color() -> bool:
    """Return True when ANSI colors should be emitted on stdout."""
    return is_interactive_tty()


def _supports_unicode_box() -> bool:
    """Return True when stdout encoding supports clean Unicode box drawing."""
    encoding = (getattr(sys.stdout, "encoding", None) or "").lower()
    return is_interactive_tty() and "utf" in encoding


def style(text: str, *codes: str) -> str:
    """Wrap text with ANSI escape codes only when stdout supports color."""
    if not codes or not supports_color():
        return text
    return f"{''.join(codes)}{text}{RESET}"


def _visible_len(text: str) -> int:
    return len(_ANSI_RE.sub("", text))


def terminal_width(default: int = 80) -> int:
    """Return a clamped terminal box width suitable for centered boxes and rules."""
    cols = shutil.get_terminal_size((default, 24)).columns
    return max(60, min(cols - 2, 80))


def _center_offset(box_width: int) -> str:
    """Return horizontal left padding to center a box inside the active terminal."""
    cols = shutil.get_terminal_size((box_width, 24)).columns
    return " " * max(0, (cols - box_width) // 2)


def _center_text(text: str, inner_width: int) -> str:
    """Center styled or plain text horizontally inside an inner box width."""
    vis = _visible_len(text)
    if vis >= inner_width:
        return text
    left = (inner_width - vis) // 2
    return f"{' ' * left}{text}"


def _box_chars() -> Tuple[str, str, str, str, str, str]:
    if _supports_unicode_box():
        return ("╭", "─", "╮", "│", "╰", "╯")
    return ("+", "-", "+", "|", "+", "+")


def _box_line(
    content: str,
    inner_width: int,
    border_color: str = VIOLET,
    margin: str = "",
) -> str:
    _, _, _, side, _, _ = _box_chars()
    pad = max(0, inner_width - _visible_len(content))
    bar = style(side, border_color)
    return f"{margin}{bar} {content}{' ' * pad} {bar}"


def render_banner(
    model: str,
    app_version: str,
    api_key_configured: bool = True,
) -> str:
    """Build the centered startup banner with the Falcon logo and clear quick options."""
    width = terminal_width()
    inner = width - 4
    margin = _center_offset(width)
    tl, horiz, tr, _side, bl, br = _box_chars()
    top = f"{margin}{style(f'{tl}{horiz * (width - 2)}{tr}', VIOLET)}"
    bottom = f"{margin}{style(f'{bl}{horiz * (width - 2)}{br}', VIOLET)}"
    divider = (
        f"{margin}"
        + style(
            f"├{'─' * (width - 2)}┤" if _supports_unicode_box() else f"+{'-' * (width - 2)}+",
            GRAY,
        )
    )

    lines: List[str] = ["", top, _box_line("", inner, margin=margin)]

    # Center the full emblem+tagline block as a cohesive unit inside the box.
    raw_logo_lines = FALCON_LOGO.splitlines()
    logo_block_width = max(_visible_len(line) for line in raw_logo_lines)
    logo_left_pad = " " * max(0, (inner - logo_block_width) // 2)

    for idx, raw_line in enumerate(raw_logo_lines):
        # Split wings/emblem from right-side text for crisp two-tone styling
        parts = raw_line.split("    ", 1)
        if len(parts) == 2:
            emblem, right = parts[0], parts[1]
            emblem_styled = style(emblem, BOLD, VIOLET if idx % 2 == 0 else WHITE)
            right_styled = style(
                right,
                BOLD if idx == 0 else DIM,
                WHITE if idx == 0 else (BRIGHT_CYAN if idx == 1 else GRAY),
            )
            content = f"{logo_left_pad}{emblem_styled}    {right_styled}"
        else:
            content = f"{logo_left_pad}{style(raw_line, BOLD, VIOLET if idx % 2 == 0 else WHITE)}"
        lines.append(_box_line(content, inner, margin=margin))

    lines.append(_box_line("", inner, margin=margin))
    lines.append(divider)

    key_badge = (
        style("Key: Ready", GREEN)
        if api_key_configured
        else style("Key: Not set (run 'setup')", YELLOW)
    )
    status_line = (
        f"{style(f'v{app_version}', BOLD, WHITE)}  •  "
        f"{style('Model:', GRAY)} {style(model, BOLD, BRIGHT_CYAN)}  •  "
        f"{key_badge}"
    )
    lines.append(_box_line(_center_text(status_line, inner), inner, margin=margin))
    lines.append(divider)
    lines.append(_box_line("", inner, margin=margin))

    intro_line = style("Quick Start — Type an option below or ask any question directly:", WHITE, BOLD)
    lines.append(_box_line(_center_text(intro_line, inner), inner, margin=margin))
    lines.append(_box_line("", inner, margin=margin))

    opt_chat = f"{style(repr('chat'), BOLD, BRIGHT_CYAN)}   {style('Open interactive AI chat', WHITE)}"
    opt_menu = f"{style(repr('menu'), BOLD, BRIGHT_CYAN)}   {style('Browse commands (arrows)', WHITE)}"
    opt_setup = f"{style(repr('setup'), BOLD, YELLOW)}  {style('Set free API key & model', WHITE)}"
    opt_help = f"{style(repr('help'), BOLD, GREEN)}   {style('Show all commands', WHITE)}"

    if inner >= 72:
        left_col_width = max(_visible_len(opt_chat), _visible_len(opt_setup)) + 4
        right_col_width = max(_visible_len(opt_menu), _visible_len(opt_help))
        cell_menu = opt_menu + (" " * max(0, right_col_width - _visible_len(opt_menu)))
        cell_help = opt_help + (" " * max(0, right_col_width - _visible_len(opt_help)))
        row_1 = f"{opt_chat}{' ' * max(2, left_col_width - _visible_len(opt_chat))}{cell_menu}"
        row_2 = f"{opt_setup}{' ' * max(2, left_col_width - _visible_len(opt_setup))}{cell_help}"
        lines.append(_box_line(_center_text(row_1, inner), inner, margin=margin))
        lines.append(_box_line(_center_text(row_2, inner), inner, margin=margin))
    else:
        for single in (opt_chat, opt_menu, opt_setup, opt_help):
            lines.append(_box_line(f"  {single}", inner, margin=margin))

    lines.append(_box_line("", inner, margin=margin))
    lines.append(bottom)
    return "\n".join(lines) + "\n"


def print_section(title: str, subtitle: str = "") -> None:
    """Print a styled section header."""
    rule = ("─" if _supports_unicode_box() else "-") * min(terminal_width(), 64)
    print(f"\n{style(title, BOLD, VIOLET)}")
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


def format_ai_response(text: str) -> str:
    """Apply lightweight terminal formatting to AI Markdown when stdout is a TTY."""
    if not is_interactive_tty():
        return text

    formatted: List[str] = []
    in_code_block = False
    for line in text.splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code_block = not in_code_block
            lang = stripped[3:].strip()
            tag = f" {lang} " if (in_code_block and lang) else ""
            formatted.append(style(f"──{tag}{'─' * max(4, 36 - len(tag))}", GRAY))
            continue
        if in_code_block:
            formatted.append(style(f"  {line}", BRIGHT_CYAN))
            continue
        if stripped.startswith("### "):
            formatted.append(style(stripped[4:], BOLD, VIOLET))
            continue
        if stripped.startswith("## "):
            formatted.append(style(stripped[3:], BOLD, VIOLET))
            continue
        if stripped.startswith("# "):
            formatted.append(style(stripped[2:], BOLD, PURPLE))
            continue

        line_out = re.sub(
            r"\*\*(.+?)\*\*",
            lambda m: style(m.group(1), BOLD, WHITE),
            line,
        )
        line_out = re.sub(
            r"`([^`]+)`",
            lambda m: style(m.group(1), BRIGHT_CYAN),
            line_out,
        )
        formatted.append(line_out)

    return "\n".join(formatted)


def print_grouped_help(commands: Iterable[Tuple[str, str]]) -> None:
    """Display available CLI commands organized into clean visual groups."""
    entry_map: Dict[str, str] = dict(commands)
    width = max((len(name) for name in entry_map), default=12)
    seen: set[str] = set()

    print(f"\n{style('Available Commands:', BOLD, VIOLET)}")
    for group_title, group_keys in _COMMAND_GROUPS:
        group_entries = [
            (key, entry_map[key]) for key in group_keys if key in entry_map
        ]
        if not group_entries:
            continue
        print(f"\n  {style(group_title, BOLD, YELLOW)}")
        for name, description in group_entries:
            seen.add(name)
            cmd_col = style(name.ljust(width), BOLD, BRIGHT_CYAN)
            print(f"    {cmd_col} - {style(description, WHITE)}")

    remaining = [(name, desc) for name, desc in entry_map.items() if name not in seen]
    if remaining:
        print(f"\n  {style('Other', BOLD, YELLOW)}")
        for name, description in remaining:
            cmd_col = style(name.ljust(width), BOLD, BRIGHT_CYAN)
            print(f"    {cmd_col} - {style(description, WHITE)}")

    tip = (
        "Tip: Ask questions directly, use ↑/↓ for history, ←/→ to edit, "
        "Tab to complete, or 'menu' to browse."
    )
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
            frame = style(next(frames), BOLD, VIOLET)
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


class StreamWriter:
    """Cleanly displays streamed AI response chunks after clearing any spinner."""

    def __init__(self, header_label: str) -> None:
        self.header_label = header_label
        self._started = False

    def write_chunk(self, delta: str, model: Optional[str] = None) -> None:
        """Write an incremental token chunk, printing the styled header on first chunk."""
        if not self._started:
            label = model or self.header_label
            header = style(f"ZSSFALCON ({label}):", BOLD, VIOLET)
            sys.stdout.write(f"\n{header}\n")
            self._started = True
        sys.stdout.write(delta)
        sys.stdout.flush()

    def finish(self) -> None:
        """Finish streamed output with clean spacing."""
        if self._started:
            sys.stdout.write("\n\n")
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
    if len(sequence) == 1 and "1" <= sequence <= "9":
        return f"NUM:{sequence}"
    return ""


def _read_raw_key() -> str:
    """Read a single keypress across POSIX terminals and Windows Command Prompt."""
    if _termios is None and _msvcrt is not None:
        raw = _msvcrt.getwch()
        if raw in ("\x00", "\xe0"):
            ext = _msvcrt.getwch()
            win_map = {"H": "UP", "P": "DOWN", "M": "RIGHT", "K": "LEFT"}
            return win_map.get(ext, "")
        return parse_key_sequence(raw)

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
    """Render the centered arrow-navigable command palette frame."""
    width = terminal_width()
    inner = width - 4
    margin = _center_offset(width)
    tl, horiz, tr, _side, bl, br = _box_chars()
    top = f"{margin}{style(f'{tl}{horiz * (width - 2)}{tr}', VIOLET)}"
    bottom = f"{margin}{style(f'{bl}{horiz * (width - 2)}{br}', VIOLET)}"
    divider = (
        f"{margin}"
        + style(
            f"├{'─' * (width - 2)}┤" if _supports_unicode_box() else f"+{'-' * (width - 2)}+",
            GRAY,
        )
    )

    header_left = style("ZSSFALCON COMMAND NAVIGATOR", BOLD, VIOLET)
    header_right = style(f"Page {cat_idx + 1}/{len(categories)}", DIM, WHITE)
    header_gap = max(1, inner - _visible_len(header_left) - _visible_len(header_right))

    lines: List[str] = [
        "\033[2J\033[H",
        top,
        _box_line(f"{header_left}{' ' * header_gap}{header_right}", inner, margin=margin),
        divider,
    ]

    tabs: List[str] = []
    for idx, (cat_title, _items) in enumerate(categories):
        if idx == cat_idx:
            tabs.append(style(f" {cat_title} ", BOLD, REVERSE, VIOLET))
        else:
            tabs.append(style(f" {cat_title} ", DIM, WHITE))
    lines.append(_box_line(" ".join(tabs), inner, margin=margin))
    lines.append(divider)
    lines.append(_box_line("", inner, margin=margin))

    _title, items = categories[cat_idx]
    cmd_col_width = max((len(usage) for _key, usage, _desc in items), default=14)
    max_desc_len = max(12, inner - cmd_col_width - 10)
    for idx, (_key, usage, desc) in enumerate(items):
        num = f"{idx + 1}."
        padded = usage.ljust(cmd_col_width)
        short_desc = (
            desc if len(desc) <= max_desc_len else desc[: max_desc_len - 3].rstrip() + "..."
        )
        if idx == item_idx:
            pointer = style("❯", BOLD, YELLOW)
            label = style(f" {padded} ", BOLD, REVERSE, VIOLET)
            row = f"{pointer} {style(num, BOLD, WHITE)} {label}  {style(short_desc, BOLD, WHITE)}"
        else:
            row = f"  {style(num, DIM, GRAY)} {style(padded, BRIGHT_CYAN)}  {style(short_desc, DIM, WHITE)}"
        lines.append(_box_line(row, inner, margin=margin))

    lines.append(_box_line("", inner, margin=margin))
    lines.append(divider)
    lines.append(
        _box_line(
            _center_text(
                style("←/→ Section  •  ↑/↓ Select  •  1-9 Quick Run  •  Enter Run  •  q Back", DIM, CYAN),
                inner,
            ),
            inner,
            margin=margin,
        )
    )
    lines.append(bottom)
    return "\n".join(lines) + "\n"


def run_interactive_menu(
    categories: Sequence[MenuCategory],
    on_select: Callable[[str], bool],
) -> None:
    """Open an interactive arrow-key command menu if running in an interactive TTY."""
    can_posix = _termios is not None and _tty is not None
    can_windows = _msvcrt is not None and _termios is None
    if (
        not categories
        or (not can_posix and not can_windows)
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
    fd = sys.stdin.fileno() if can_posix else None
    old_settings = _termios.tcgetattr(fd) if (can_posix and _termios is not None and fd is not None) else None
    selected_command: Optional[str] = None

    try:
        if can_posix and _tty is not None and fd is not None:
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
            elif action.startswith("NUM:") and current_items:
                num_idx = int(action.split(":", 1)[1]) - 1
                if 0 <= num_idx < len(current_items):
                    selected_command = current_items[num_idx][0]
                    break
            elif action == "ENTER" and current_items:
                selected_command = current_items[item_idx][0]
                break
            elif action == "QUIT":
                break
    finally:
        if can_posix and _termios is not None and fd is not None and old_settings is not None:
            _termios.tcsetattr(fd, _termios.TCSADRAIN, old_settings)
        sys.stdout.write("\033[2J\033[H")
        sys.stdout.flush()

    if selected_command is not None:
        print(style(f"Running '{selected_command}'...\n", DIM, VIOLET))
        on_select(selected_command)
