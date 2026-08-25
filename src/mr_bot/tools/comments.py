"""Tools for reading existing review threads and posting new feedback."""

from __future__ import annotations

from ..config import get_settings
from ..diff_parser import parse_diff
from ..github_integration import GitHubClient, GitHubError, github_client
from ..schema import RepoRef, ReviewCommentInput, ReviewThread
from ._common import ToolResult, guard

REVIEW_EVENTS = frozenset({"COMMENT", "APPROVE", "REQUEST_CHANGES"})


@guard
async def list_review_comments(
    repo_url: str, pr_number: int, include_resolved: bool = False
) -> ToolResult:
    """List the review threads already on a pull request.

    Call this before posting. It tells you what has been raised, what the author
    resolved, and gives you the `thread_id` values that `update_review_status` needs.
    Threads marked `is_outdated` sit on code the author has since changed.

    Args:
        repo_url: Repository URL or `owner/repo`.
        pr_number: The pull request number.
        include_resolved: Include threads already marked resolved.
    """
    repo = RepoRef.from_url(repo_url)
    async with github_client() as gh:
        threads = await gh.list_review_threads(repo, pr_number)
    visible = [t for t in threads if include_resolved or not t.is_resolved]
    return {
        "count": len(visible),
        "resolved_count": sum(1 for t in threads if t.is_resolved),
        "threads": [t.model_dump() for t in visible],
    }


@guard
async def submit_review_comment(
    repo_url: str,
    pr_number: int,
    summary: str = "",
    comments: list[ReviewCommentInput] | None = None,
    event: str = "COMMENT",
    skip_duplicates: bool = True,
    validate_lines: bool = True,
) -> ToolResult:
    """Post review feedback as one GitHub review with inline comments.

    Every inline comment must sit on a line that appears in the PR diff — use the
    `commentable_lines` from `get_pr_details`. Comments on lines outside the diff, or
    that repeat an open thread, are returned in `skipped` rather than posted.

    Args:
        repo_url: Repository URL or `owner/repo`.
        pr_number: The pull request number.
        summary: Top-level review body. Required when `comments` is empty.
        comments: Inline comments, each with `path`, `line`, and `body`.
        event: `COMMENT`, `REQUEST_CHANGES`, or `APPROVE`.
        skip_duplicates: Drop comments matching an open thread on the same line.
        validate_lines: Drop comments on lines that are not part of the diff.
    """
    repo = RepoRef.from_url(repo_url)
    requested = comments or []
    _check_event(event, summary, requested)
    async with github_client() as gh:
        postable, skipped = await _partition(
            gh, repo, pr_number, requested, skip_duplicates, validate_lines
        )
        if not postable and not summary:
            return {"review": None, "posted": [], "skipped": skipped}
        review = await gh.create_review(repo, pr_number, summary, event, postable)
    return {
        "review": {"id": review.get("id"), "url": review.get("html_url", "")},
        "posted": [c.model_dump() for c in postable],
        "skipped": skipped,
    }


TOOLS = (list_review_comments, submit_review_comment)


def _check_event(event: str, summary: str, comments: list[ReviewCommentInput]) -> None:
    if event not in REVIEW_EVENTS:
        raise ValueError(f"event must be one of {sorted(REVIEW_EVENTS)}, got {event!r}")
    if not summary and not comments:
        raise ValueError("Provide a `summary`, inline `comments`, or both.")


async def _partition(
    gh: GitHubClient,
    repo: RepoRef,
    pr_number: int,
    comments: list[ReviewCommentInput],
    skip_duplicates: bool,
    validate_lines: bool,
) -> tuple[list[ReviewCommentInput], list[dict[str, str]]]:
    """Split requested comments into ones to post and ones to drop, with reasons."""
    allowed = await _commentable_lines(gh, repo, pr_number) if validate_lines else None
    taken = await _open_thread_keys(gh, repo, pr_number) if skip_duplicates else set()
    postable: list[ReviewCommentInput] = []
    skipped: list[dict[str, str]] = []
    for comment in comments:
        reason = _rejection(comment, allowed, taken)
        if reason:
            skipped.append(
                {"path": comment.path, "line": str(comment.line), "reason": reason}
            )
        else:
            postable.append(comment)
            taken.add((comment.path, comment.line))
    return postable, skipped


def _rejection(
    comment: ReviewCommentInput,
    allowed: dict[str, set[int]] | None,
    taken: set[tuple[str, int]],
) -> str | None:
    """Explain why a comment cannot be posted, or None when it can."""
    if (comment.path, comment.line) in taken:
        return "An open review thread already covers this line."
    if allowed is None:
        return None
    if comment.path not in allowed:
        return f"{comment.path} is not among the files changed in this PR."
    if comment.line not in allowed[comment.path]:
        return f"Line {comment.line} is not part of the diff for {comment.path}."
    return None


async def _commentable_lines(
    gh: GitHubClient, repo: RepoRef, pr_number: int
) -> dict[str, set[int]]:
    diff_text = await gh.get_pull_request_diff(repo, pr_number)
    diff = parse_diff(diff_text, get_settings().max_diff_bytes)
    return {f.path: set(f.commentable_lines) for f in diff.files}


async def _open_thread_keys(
    gh: GitHubClient, repo: RepoRef, pr_number: int
) -> set[tuple[str, int]]:
    """Path/line pairs that already carry an open thread from us."""
    try:
        threads = await gh.list_review_threads(repo, pr_number)
    except GitHubError:
        return set()  # Dedup is best-effort; never block posting on it.
    return {
        (t.path, t.line)
        for t in threads
        if t.line is not None and not t.is_resolved and _is_ours(t)
    }


def _is_ours(thread: ReviewThread) -> bool:
    """Match the configured bot login, or treat any open thread as ours if unset."""
    bot_login = get_settings().bot_login
    return not bot_login or thread.author.lower() == bot_login.lower()
