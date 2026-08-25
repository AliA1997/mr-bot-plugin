"""Tool for closing the loop on feedback the bot has already given."""

from __future__ import annotations

from ..github_integration import GitHubClient, github_client
from ..schema import RepoRef, ReviewStatus, ReviewThread
from ._common import ToolResult, guard


@guard
async def update_review_status(
    repo_url: str,
    pr_number: int,
    thread_id: str,
    status: ReviewStatus,
    note: str = "",
) -> ToolResult:
    """Mark a review thread resolved, or reopen it as still needing work.

    Resolve only after checking the current code — read the thread's file at the PR's
    latest `head_sha` and confirm the change actually addresses what you raised. Get
    `thread_id` from `list_review_comments`.

    Args:
        repo_url: Repository URL or `owner/repo`.
        pr_number: The pull request number.
        thread_id: GraphQL thread id from `list_review_comments`.
        status: `resolved` when the fix landed, `needs_work` to reopen it.
        note: Optional reply posted to the thread before the status changes.
    """
    repo = RepoRef.from_url(repo_url)
    resolve = status is ReviewStatus.RESOLVED
    async with github_client() as gh:
        thread = await _find_thread(gh, repo, pr_number, thread_id)
        if note and thread.comment_id:
            await gh.reply_to_comment(repo, pr_number, thread.comment_id, note)
        is_resolved = await gh.set_thread_resolution(thread_id, resolve)
    return {
        "thread_id": thread_id,
        "path": thread.path,
        "line": thread.line,
        "status": ReviewStatus.RESOLVED if is_resolved else ReviewStatus.NEEDS_WORK,
        "note_posted": bool(note and thread.comment_id),
    }


TOOLS = (update_review_status,)


async def _find_thread(
    gh: GitHubClient, repo: RepoRef, pr_number: int, thread_id: str
) -> ReviewThread:
    """Look the thread up so we can reply to it and report what we changed."""
    threads = await gh.list_review_threads(repo, pr_number)
    for thread in threads:
        if thread.thread_id == thread_id:
            return thread
    raise ValueError(
        f"No review thread {thread_id!r} on PR #{pr_number}. "
        "Call list_review_comments to get current thread ids."
    )
