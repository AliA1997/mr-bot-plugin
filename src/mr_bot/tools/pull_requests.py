"""Tools that pull pull-request context into the agent's working set."""

from __future__ import annotations

from typing import Any

from ..config import get_settings
from ..diff_parser import parse_diff
from ..github_integration import github_client
from ..schema import DiffSummary, FileContent, PullRequestDetails, RepoRef
from ._common import ToolResult, clip, guard, number_lines


@guard
async def list_pull_requests(
    repo_url: str, state: str = "open", limit: int = 30
) -> ToolResult:
    """List pull requests on a GitHub repository.

    Start here when the user gives you a repository URL. Use it to confirm the repo is
    reachable and to choose which PR to review.

    Args:
        repo_url: Repository URL or `owner/repo`, e.g. https://github.com/octocat/hello.
        state: `open`, `closed`, or `all`. Defaults to `open`.
        limit: Maximum PRs to return, newest-updated first.
    """
    repo = RepoRef.from_url(repo_url)
    async with github_client() as gh:
        prs = await gh.list_pull_requests(repo, state=state, limit=limit)
    return {
        "repository": repo.slug,
        "count": len(prs),
        "pull_requests": [pr.model_dump() for pr in prs],
    }


@guard
async def get_pr_details(
    repo_url: str,
    pr_number: int,
    include_diff: bool = True,
    paths: list[str] | None = None,
) -> ToolResult:
    """Fetch a pull request's metadata and its parsed diff.

    The diff is returned per file with hunks and the exact new-file line numbers you may
    comment on (`commentable_lines`). Pass `paths` to re-fetch a single file's hunks
    when a large diff came back truncated.

    Args:
        repo_url: Repository URL or `owner/repo`.
        pr_number: The pull request number.
        include_diff: Set False for metadata only (cheap, no diff download).
        paths: Optional file paths to keep; everything else is dropped.
    """
    repo = RepoRef.from_url(repo_url)
    max_bytes = get_settings().max_diff_bytes
    async with github_client() as gh:
        raw = await gh.get_pull_request(repo, pr_number)
        diff_text = await gh.get_pull_request_diff(repo, pr_number) if include_diff else ""
    diff = _filter_paths(parse_diff(diff_text, max_bytes), paths)
    return {"pull_request": _to_details(raw, diff).model_dump()}


@guard
async def read_repository_file(
    repo_url: str,
    path: str,
    ref: str | None = None,
    start_line: int = 1,
    end_line: int | None = None,
) -> ToolResult:
    """Read a repository file with line numbers, for context around a diff.

    Use this when a hunk alone is not enough to judge a change — for example to see the
    rest of a function, its imports, or a helper it calls. Pass the PR's `head_sha` as
    `ref` so you read the code as the PR leaves it.

    Args:
        repo_url: Repository URL or `owner/repo`.
        path: Path relative to the repository root.
        ref: Branch, tag, or commit SHA. Defaults to the repository's HEAD.
        start_line: First line to return (1-based).
        end_line: Last line to return. Defaults to the end of the file.
    """
    repo = RepoRef.from_url(repo_url)
    max_bytes = get_settings().max_file_bytes
    async with github_client() as gh:
        raw = await gh.get_file(repo, path, ref)
    sliced = _slice_file(raw, path, ref, start_line, end_line, max_bytes)
    return {"file": sliced.model_dump()}


TOOLS = (list_pull_requests, get_pr_details, read_repository_file)


def _filter_paths(diff: DiffSummary, paths: list[str] | None) -> DiffSummary:
    """Context pruning: keep only the files the agent asked for."""
    if not paths:
        return diff
    wanted = set(paths)
    kept = [f for f in diff.files if f.path in wanted or f.previous_path in wanted]
    return diff.model_copy(update={"files": kept})


def _to_details(raw: dict[str, Any], diff: DiffSummary) -> PullRequestDetails:
    head = raw.get("head") or {}
    return PullRequestDetails(
        number=raw["number"],
        title=raw.get("title", ""),
        state=raw.get("state", ""),
        draft=bool(raw.get("draft")),
        author=(raw.get("user") or {}).get("login", ""),
        base_ref=(raw.get("base") or {}).get("ref", ""),
        head_ref=head.get("ref", ""),
        head_sha=head.get("sha", ""),
        url=raw.get("html_url", ""),
        updated_at=raw.get("updated_at", ""),
        body=raw.get("body") or "",
        changed_files=raw.get("changed_files", 0),
        additions=raw.get("additions", 0),
        deletions=raw.get("deletions", 0),
        mergeable_state=raw.get("mergeable_state", ""),
        diff=diff,
    )


def _slice_file(
    raw: str,
    path: str,
    ref: str | None,
    start_line: int,
    end_line: int | None,
    max_bytes: int,
) -> FileContent:
    """Return the requested line range, numbered and capped to the byte budget."""
    lines = raw.splitlines()
    first = max(1, start_line)
    last = min(len(lines), end_line or len(lines))
    selected = lines[first - 1 : last] if first <= last else []
    body, complete = clip(number_lines(selected, first), max_bytes)
    return FileContent(
        path=path,
        ref=ref or "HEAD",
        start_line=first,
        end_line=last,
        total_lines=len(lines),
        content=body,
        truncated=not complete,
    )
