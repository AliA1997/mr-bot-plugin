"""Tool registry — every capability the agent can call during a review cycle."""

from __future__ import annotations

from mcp.server.fastmcp import FastMCP

from . import comments, pull_requests, review_status

MODULES = (pull_requests, comments, review_status)


def register_all(mcp: FastMCP) -> None:
    """Register every tool from every module against the server."""
    for module in MODULES:
        for tool in module.TOOLS:
            mcp.tool()(tool)


__all__ = ["register_all"]
