"""Entry point: builds the MR Bot FastMCP server and serves it over stdio."""

from __future__ import annotations

import sys

from mcp.server.fastmcp import FastMCP

from .config import get_settings
from .tools import register_all

INSTRUCTIONS = """
MR Bot reviews GitHub pull requests.

A full review cycle:
1. `list_pull_requests` to confirm the repository and pick a PR.
2. `get_pr_details` for the description and the parsed diff. Each file carries
   `commentable_lines` — the only line numbers GitHub accepts inline comments on.
3. `read_repository_file` at the PR's `head_sha` for context a hunk does not show.
4. `list_review_comments` to see what was already raised and avoid repeating it.
5. `submit_review_comment` to post findings as a single review.
6. `update_review_status` to resolve a thread once the code actually fixes it.

Comment on the changed lines, not the whole file. Every finding should name a
concrete problem in the diff.
""".strip()


def create_server() -> FastMCP:
    """Build the server with every tool registered."""
    mcp = FastMCP(name="mr-bot", instructions=INSTRUCTIONS)
    register_all(mcp)
    return mcp


def main() -> None:
    """Run the server on stdio, warning early if credentials are missing."""
    if not get_settings().has_token:
        print(
            "mr-bot: GITHUB_TOKEN is not set; every tool will return an error. "
            "Copy .env.example to .env and add a token.",
            file=sys.stderr,
        )
    create_server().run(transport="stdio")


if __name__ == "__main__":
    main()
