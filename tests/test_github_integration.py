"""Integration tests for the GitHub wrapper against a mocked transport."""

from __future__ import annotations

from typing import Any, Callable

import httpx
import pytest

from mr_bot.github_integration import GitHubError, _backoff_seconds
from mr_bot.schema import RepoRef, ReviewCommentInput

from .conftest import PR_PAYLOAD, SAMPLE_DIFF, FakeGitHub

REPO = RepoRef(owner="acme", repo="widget")


async def test_list_pull_requests_maps_github_fields(
    fake_github: FakeGitHub, client_factory: Callable[[], Any]
) -> None:
    fake_github.route("GET /repos/acme/widget/pulls", [PR_PAYLOAD])
    prs = await client_factory().list_pull_requests(REPO)
    assert prs[0].number == 7
    assert prs[0].author == "contributor"
    assert prs[0].head_sha == "abc123"


async def test_paginate_stops_on_a_short_page(
    fake_github: FakeGitHub, client_factory: Callable[[], Any]
) -> None:
    fake_github.route("GET /repos/acme/widget/pulls", [PR_PAYLOAD])
    await client_factory().list_pull_requests(REPO, limit=250)
    assert len(fake_github.requests) == 1


async def test_diff_is_requested_with_the_diff_media_type(
    fake_github: FakeGitHub, client_factory: Callable[[], Any]
) -> None:
    fake_github.route("GET /repos/acme/widget/pulls/7", SAMPLE_DIFF)
    diff = await client_factory().get_pull_request_diff(REPO, 7)
    assert diff.startswith("diff --git")
    assert fake_github.requests[0].headers["accept"] == "application/vnd.github.v3.diff"


async def test_client_errors_are_raised_with_githubs_message(
    fake_github: FakeGitHub, client_factory: Callable[[], Any]
) -> None:
    fake_github.route("GET /repos/acme/widget/pulls/7", {"message": "Not Found"}, 404)
    with pytest.raises(GitHubError, match="404: Not Found") as excinfo:
        await client_factory().get_pull_request(REPO, 7)
    assert excinfo.value.status == 404


async def test_transient_failures_are_retried(
    fake_github: FakeGitHub, client_factory: Callable[[], Any], monkeypatch
) -> None:
    monkeypatch.setattr("mr_bot.github_integration.asyncio.sleep", _no_sleep)
    attempts = {"n": 0}

    def flaky(_request: httpx.Request) -> Any:
        attempts["n"] += 1
        return PR_PAYLOAD

    fake_github.route("GET /repos/acme/widget/pulls/7", flaky, 503)
    with pytest.raises(GitHubError, match="503"):
        await client_factory().get_pull_request(REPO, 7)
    assert attempts["n"] == 5  # initial call plus max_retries


async def test_graphql_errors_become_exceptions(
    fake_github: FakeGitHub, client_factory: Callable[[], Any]
) -> None:
    fake_github.route("POST /graphql", {"errors": [{"message": "Bad thread id"}]})
    with pytest.raises(GitHubError, match="Bad thread id"):
        await client_factory().set_thread_resolution("t1", True)


async def test_review_threads_are_paged_and_flattened(
    fake_github: FakeGitHub, client_factory: Callable[[], Any]
) -> None:
    pages = iter([_threads_page(True, "cur"), _threads_page(False, None)])
    fake_github.route("POST /graphql", lambda _r: next(pages))
    threads = await client_factory().list_review_threads(REPO, 7)
    assert len(threads) == 2
    assert threads[0].thread_id == "PRRT_1"
    assert threads[0].author == "mr-bot"
    assert threads[0].reply_count == 1


async def test_multi_line_comments_carry_a_start_side(
    fake_github: FakeGitHub, client_factory: Callable[[], Any]
) -> None:
    fake_github.route("POST /repos/acme/widget/pulls/7/reviews", {"id": 1}, 200)
    comment = ReviewCommentInput(path="a.py", line=12, body="x", start_line=10)
    await client_factory().create_review(REPO, 7, "", "COMMENT", [comment])
    posted = fake_github.body()["comments"][0]
    assert posted["start_line"] == 10
    assert posted["start_side"] == "RIGHT"


def test_backoff_honours_retry_after() -> None:
    response = httpx.Response(429, headers={"retry-after": "12"})
    assert _backoff_seconds(response, 0) == 12.0


def test_backoff_waits_for_the_rate_limit_reset() -> None:
    import time

    headers = {
        "x-ratelimit-remaining": "0",
        "x-ratelimit-reset": str(int(time.time()) + 30),
    }
    assert 25 <= _backoff_seconds(httpx.Response(403, headers=headers), 0) <= 30


def test_backoff_falls_back_to_capped_exponential() -> None:
    assert _backoff_seconds(httpx.Response(503), 10) == 60.0


async def _no_sleep(_seconds: float) -> None:
    return None


def _threads_page(has_next: bool, cursor: str | None) -> dict[str, Any]:
    node = {
        "id": "PRRT_1" if has_next else "PRRT_2",
        "isResolved": False,
        "isOutdated": False,
        "path": "src/app.py",
        "line": 11,
        "comments": {
            "totalCount": 2,
            "nodes": [
                {
                    "databaseId": 555,
                    "body": "Guard against an empty name.",
                    "url": "https://github.com/acme/widget/pull/7#discussion_r555",
                    "author": {"login": "mr-bot"},
                }
            ],
        },
    }
    return {
        "data": {
            "repository": {
                "pullRequest": {
                    "reviewThreads": {
                        "pageInfo": {"hasNextPage": has_next, "endCursor": cursor},
                        "nodes": [node],
                    }
                }
            }
        }
    }
