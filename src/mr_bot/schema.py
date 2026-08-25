"""Pydantic models for PR data, diffs, and review feedback."""

from __future__ import annotations

import re
from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, field_validator

REPO_URL_RE = re.compile(
    r"^(?:https?://[^/]+/|git@[^:]+:)?(?P<owner>[\w.-]+)/(?P<repo>[\w.-]+?)(?:\.git)?/?$"
)


class RepoRef(BaseModel):
    """An `owner/repo` pair parsed from any form of GitHub URL."""

    owner: str
    repo: str

    @classmethod
    def from_url(cls, url: str) -> "RepoRef":
        """Accept `owner/repo`, an https URL, or an SSH remote."""
        cleaned = url.strip()
        for suffix in ("/pulls", "/pull", "/tree", "/blob"):
            cleaned = cleaned.split(suffix, 1)[0]
        match = REPO_URL_RE.match(cleaned)
        if not match:
            raise ValueError(
                f"{url!r} is not a GitHub repository URL. "
                "Expected something like https://github.com/owner/repo."
            )
        return cls(owner=match["owner"], repo=match["repo"])

    @property
    def slug(self) -> str:
        return f"{self.owner}/{self.repo}"


class DiffHunk(BaseModel):
    """One `@@` block, with the new-file line numbers already resolved."""

    header: str
    old_start: int
    old_lines: int
    new_start: int
    new_lines: int
    content: str
    added_lines: list[int] = Field(default_factory=list)
    removed_lines: list[int] = Field(default_factory=list)


class FileDiff(BaseModel):
    """A single file's change set within a pull request."""

    path: str
    previous_path: str | None = None
    status: Literal["added", "modified", "removed", "renamed", "binary"] = "modified"
    additions: int = 0
    deletions: int = 0
    hunks: list[DiffHunk] = Field(default_factory=list)
    truncated: bool = False

    @property
    def commentable_lines(self) -> list[int]:
        """New-file lines GitHub will accept an inline comment on."""
        return sorted({line for hunk in self.hunks for line in hunk.added_lines})


class DiffSummary(BaseModel):
    """The parsed diff plus the totals an LLM needs to prioritise reading."""

    files: list[FileDiff] = Field(default_factory=list)
    total_additions: int = 0
    total_deletions: int = 0
    truncated: bool = False


class PullRequestSummary(BaseModel):
    """Lightweight PR listing entry."""

    number: int
    title: str
    state: str
    draft: bool = False
    author: str = ""
    base_ref: str = ""
    head_ref: str = ""
    head_sha: str = ""
    url: str = ""
    updated_at: str = ""


class PullRequestDetails(PullRequestSummary):
    """Full PR context: description, merge target, and the parsed diff."""

    body: str = ""
    changed_files: int = 0
    additions: int = 0
    deletions: int = 0
    mergeable_state: str = ""
    diff: DiffSummary = Field(default_factory=DiffSummary)


class FileContent(BaseModel):
    """A slice of a repository file, numbered so comments can cite lines."""

    path: str
    ref: str
    start_line: int
    end_line: int
    total_lines: int
    content: str
    truncated: bool = False


class ReviewCommentInput(BaseModel):
    """One inline suggestion the agent wants to post."""

    path: str = Field(min_length=1)
    line: int = Field(gt=0, description="Line number in the *new* version of the file.")
    body: str = Field(min_length=1)
    side: Literal["LEFT", "RIGHT"] = "RIGHT"
    start_line: int | None = Field(default=None, gt=0)

    @field_validator("start_line")
    @classmethod
    def _start_before_end(cls, value: int | None, info) -> int | None:
        line = info.data.get("line")
        if value is not None and line is not None and value > line:
            raise ValueError("start_line must be less than or equal to line")
        return value


class ReviewThread(BaseModel):
    """An existing review conversation, used for dedup and resolution."""

    thread_id: str = Field(description="GraphQL node id, required to resolve.")
    comment_id: int | None = None
    path: str = ""
    line: int | None = None
    author: str = ""
    body: str = ""
    is_resolved: bool = False
    is_outdated: bool = False
    reply_count: int = 0
    url: str = ""


class ReviewStatus(StrEnum):
    """What `update_review_status` should do to a thread."""

    RESOLVED = "resolved"
    NEEDS_WORK = "needs_work"
