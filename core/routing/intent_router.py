from __future__ import annotations

from dataclasses import dataclass
import difflib
from typing import Iterable, Literal, Mapping, Optional, Protocol

IntentKind = Literal["empty", "command", "natural_language", "unknown"]


class CommandLike(Protocol):
    """Minimal command descriptor needed by the intent router."""

    @property
    def name(self) -> str: ...

    @property
    def takes_args(self) -> bool: ...


@dataclass(frozen=True)
class ParsedIntent:
    """Structured classification of raw user input."""

    kind: IntentKind
    command_name: str = ""
    args: str = ""
    prompt: str = ""
    suggestion: Optional[str] = None


def route_input(
    raw_text: str,
    commands: Mapping[str, CommandLike],
    has_ai_fallback: bool = True,
) -> ParsedIntent:
    """Classify raw terminal input into command, natural-language, empty, or unknown."""
    stripped = raw_text.strip()
    if not stripped:
        return ParsedIntent(kind="empty")

    exact_key = stripped.lower()
    exact_cmd = commands.get(exact_key)
    if exact_cmd is not None:
        return ParsedIntent(kind="command", command_name=exact_cmd.name, args="")

    parts = stripped.split(maxsplit=1)
    first_token = parts[0].lower()
    candidate = commands.get(first_token)
    if candidate is not None:
        if candidate.takes_args:
            trailing = parts[1].strip() if len(parts) > 1 else ""
            return ParsedIntent(kind="command", command_name=candidate.name, args=trailing)
        # Registered no-arg command invoked with unexpected trailing text.
        return ParsedIntent(kind="unknown", command_name=first_token, suggestion=None)

    if has_ai_fallback and (
        stripped.startswith("?") or len(parts) > 1 or stripped.endswith("?")
    ):
        prompt = stripped[1:].strip() if stripped.startswith("?") else stripped
        return ParsedIntent(kind="natural_language", prompt=prompt)

    suggestion = find_closest_command(first_token, commands.keys())
    return ParsedIntent(kind="unknown", command_name=first_token, suggestion=suggestion)


def find_closest_command(token: str, command_names: Iterable[str]) -> Optional[str]:
    """Return the closest registered command name for typo hints, if any."""
    matches = difflib.get_close_matches(token, list(command_names), n=1, cutoff=0.6)
    return matches[0] if matches else None
