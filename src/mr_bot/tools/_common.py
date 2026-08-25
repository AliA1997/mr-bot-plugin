"""Shared plumbing for the MCP tool layer: error shaping and context pruning."""

from __future__ import annotations

import functools
from typing import Any, Awaitable, Callable

from pydantic import ValidationError

from ..github_integration import GitHubError

ToolResult = dict[str, Any]
HANDLED_ERRORS = (GitHubError, ValidationError, ValueError, KeyError)


def guard(func: Callable[..., Awaitable[ToolResult]]) -> Callable[..., Awaitable[ToolResult]]:
    """Return failures as data so the agent can react instead of crashing."""

    @functools.wraps(func)
    async def wrapper(*args: Any, **kwargs: Any) -> ToolResult:
        try:
            return {"ok": True, **await func(*args, **kwargs)}
        except HANDLED_ERRORS as exc:
            return {"ok": False, "error": _describe(exc)}

    return wrapper


def _describe(exc: Exception) -> str:
    if isinstance(exc, KeyError):
        return f"Unexpected GitHub response, missing field {exc}."
    return str(exc)


def clip(text: str, max_bytes: int) -> tuple[str, bool]:
    """Cut `text` to a byte budget on a character boundary."""
    encoded = text.encode()
    if len(encoded) <= max_bytes:
        return text, True
    return encoded[:max_bytes].decode(errors="ignore"), False


def number_lines(lines: list[str], start: int) -> str:
    """Prefix each line with its file line number so comments can cite it."""
    width = len(str(start + len(lines) - 1))
    return "\n".join(
        f"{start + offset:>{width}} | {line}" for offset, line in enumerate(lines)
    )
