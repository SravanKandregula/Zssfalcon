from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Dict, List, Literal, Optional

from core.logger import get_logger

logger = get_logger("tools.registry")

PermissionLevel = Literal["read_only", "confirm_required"]
ToolHandler = Callable[[str], str]
ConfirmCallback = Callable[[str], bool]


class ToolExecutionError(Exception):
    """Raised when a tool is unknown, denied by user, or fails safely."""


@dataclass(frozen=True)
class ToolSpec:
    """Metadata and handler for an allowlisted ZSSFALCON local tool."""

    name: str
    description: str
    permission: PermissionLevel
    handler: ToolHandler


class ToolRegistry:
    """Allowlisted registry enforcing confirmation gates for sensitive tools."""

    def __init__(self) -> None:
        self._tools: Dict[str, ToolSpec] = {}

    def register(
        self,
        name: str,
        handler: ToolHandler,
        description: str,
        permission: PermissionLevel = "read_only",
    ) -> None:
        """Register a local tool under a normalized lowercase name."""
        key = name.strip().lower()
        if not key:
            raise ValueError("Tool name cannot be empty.")
        self._tools[key] = ToolSpec(
            name=key,
            description=description,
            permission=permission,
            handler=handler,
        )

    def get(self, name: str) -> Optional[ToolSpec]:
        """Look up a tool specification by name."""
        return self._tools.get(name.strip().lower())

    def list_tools(self) -> List[ToolSpec]:
        """Return registered tools in registration order."""
        return list(self._tools.values())

    def execute(
        self,
        name: str,
        arg: str = "",
        confirm_fn: Optional[ConfirmCallback] = None,
    ) -> str:
        """Execute an allowlisted tool after checking its permission gate."""
        spec = self.get(name)
        if spec is None:
            raise ToolExecutionError(f"Unknown tool '{name.strip()}'.")

        if spec.permission == "confirm_required":
            prompt = f"Allow tool '{spec.name}' with argument '{arg}'?"
            approved = confirm_fn(prompt) if confirm_fn is not None else False
            if not approved:
                logger.info("Tool execution cancelled by user: %s", spec.name)
                raise ToolExecutionError(f"Tool '{spec.name}' cancelled (confirmation required).")

        logger.info("Executing tool '%s' (%s)", spec.name, spec.permission)
        try:
            return spec.handler(arg)
        except ToolExecutionError:
            raise
        except Exception as exc:
            logger.error("Tool '%s' failed: %s", spec.name, exc)
            raise ToolExecutionError(f"Tool '{spec.name}' failed: {exc}") from exc
