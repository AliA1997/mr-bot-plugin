"""Unit tests for input validation — the first line of defence against bad tool calls."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from mr_bot.schema import RepoRef, ReviewCommentInput, ReviewStatus


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/AliA1997/alsaqr-meetup",
        "https://github.com/AliA1997/alsaqr-meetup/",
        "https://github.com/AliA1997/alsaqr-meetup.git",
        "https://github.com/AliA1997/alsaqr-meetup/pull/12",
        "git@github.com:AliA1997/alsaqr-meetup.git",
        "AliA1997/alsaqr-meetup",
    ],
)
def test_repo_ref_accepts_every_common_url_form(url: str) -> None:
    assert RepoRef.from_url(url).slug == "AliA1997/alsaqr-meetup"


@pytest.mark.parametrize("url", ["", "not a url", "https://github.com/only-owner"])
def test_repo_ref_rejects_malformed_urls(url: str) -> None:
    with pytest.raises(ValueError, match="GitHub repository URL"):
        RepoRef.from_url(url)


def test_review_comment_requires_a_positive_line() -> None:
    with pytest.raises(ValidationError):
        ReviewCommentInput(path="a.py", line=0, body="nope")


def test_review_comment_rejects_inverted_multi_line_range() -> None:
    with pytest.raises(ValidationError, match="start_line"):
        ReviewCommentInput(path="a.py", line=5, body="x", start_line=9)


def test_review_comment_defaults_to_the_new_file_side() -> None:
    comment = ReviewCommentInput(path="a.py", line=5, body="x")
    assert comment.side == "RIGHT"
    assert comment.start_line is None


def test_review_status_serialises_as_its_string_value() -> None:
    assert ReviewStatus("resolved") is ReviewStatus.RESOLVED
    assert f"{ReviewStatus.NEEDS_WORK}" == "needs_work"
