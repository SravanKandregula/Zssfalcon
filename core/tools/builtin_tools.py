from __future__ import annotations

import ast
from datetime import datetime
import operator
from pathlib import Path
from typing import Callable, Dict, Union

from core.services.file_service import FileSecurityError, FileService
from core.tools.registry import ToolExecutionError, ToolRegistry

_Number = Union[int, float]
_BIN_OPS: Dict[type[ast.operator], Callable[[_Number, _Number], _Number]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
}
_UNARY_OPS: Dict[type[ast.unaryop], Callable[[_Number], _Number]] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


def _eval_math_node(node: ast.AST) -> _Number:
    if isinstance(node, ast.Expression):
        return _eval_math_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return node.value
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return _UNARY_OPS[type(node.op)](_eval_math_node(node.operand))
    if isinstance(node, ast.BinOp):
        left = _eval_math_node(node.left)
        right = _eval_math_node(node.right)
        if isinstance(node.op, ast.Pow):
            if abs(right) > 1000 or abs(left) > 1_000_000:
                raise ToolExecutionError("Exponentiation bounds exceeded.")
            return left**right
        op_fn = _BIN_OPS.get(type(node.op))
        if op_fn is None:
            raise ToolExecutionError("Unsupported arithmetic operator.")
        if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and right == 0:
            raise ToolExecutionError("Division by zero.")
        return op_fn(left, right)
    raise ToolExecutionError("Only basic arithmetic expressions are allowed.")


def tool_current_datetime(_arg: str = "") -> str:
    """Return the current local date and time."""
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def tool_calculator(expression: str) -> str:
    """Safely evaluate a basic arithmetic expression without eval()."""
    cleaned = expression.strip()
    if not cleaned:
        raise ToolExecutionError("Usage: calc <expression>")
    if len(cleaned) > 120:
        raise ToolExecutionError("Expression is too long.")
    try:
        tree = ast.parse(cleaned, mode="eval")
    except SyntaxError as exc:
        raise ToolExecutionError(f"Invalid arithmetic expression: {exc.msg}") from exc
    result = _eval_math_node(tree)
    return str(result)


def tool_workspace_list(raw_dir: str = "") -> str:
    """List non-hidden entries in a directory (defaults to current working dir)."""
    target = Path(raw_dir.strip() or ".").expanduser()
    if not target.exists() or not target.is_dir():
        raise ToolExecutionError(f"Directory not found: {target}")
    entries = sorted(
        (p.name + ("/" if p.is_dir() else "") for p in target.iterdir() if not p.name.startswith(".")),
        key=str.lower,
    )
    if not entries:
        return "(empty directory)"
    shown = entries[:50]
    suffix = f"\n... ({len(entries) - 50} more)" if len(entries) > 50 else ""
    return "\n".join(shown) + suffix


def tool_read_file_excerpt(raw_path: str) -> str:
    """Read a safe excerpt (first 1,500 chars) of a non-sensitive UTF-8 text file."""
    if not raw_path.strip():
        raise ToolExecutionError("Usage: read-file <path>")
    service = FileService()
    try:
        loaded = service.load_text_file(raw_path, chunk_chars=1500)
    except (FileNotFoundError, ValueError, FileSecurityError, UnicodeDecodeError, OSError) as exc:
        raise ToolExecutionError(str(exc)) from exc
    excerpt = loaded.content[:1500]
    suffix = "\n... [truncated]" if len(loaded.content) > 1500 else ""
    return excerpt + suffix


def build_default_tool_registry() -> ToolRegistry:
    """Create the default allowlisted ToolRegistry with safe read-only tools."""
    registry = ToolRegistry()
    registry.register("now", tool_current_datetime, "Show current local date and time", "read_only")
    registry.register("calc", tool_calculator, "Evaluate basic arithmetic safely", "read_only")
    registry.register("ls", tool_workspace_list, "List non-hidden files in a directory", "read_only")
    registry.register("read-file", tool_read_file_excerpt, "Read a safe UTF-8 file excerpt", "read_only")
    return registry
