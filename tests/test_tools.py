"""End-to-end tests of the MCP tools, driven through the server's call_tool path."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from mcp.server.fastmcp import FastMCP

from .conftest import PR_PAYLOAD, SAMPLE_DIFF, FakeGitHub

REPO_URL = "https://github.com/acme/widget"
FILE_BODY = "\n".join(f"line {n}" for n in range(1, 21))


async def call(server: FastMCP, name: str, **arguments: Any) -> dict[str, Any]:
    """Invoke a tool the way an MCP client would and return its structured result."""
    _content, structured = await server.call_tool(name, arguments)
    return structured


def route_pull_request(fake: FakeGitHub) -> None:
    """One path serves both the JSON payload and the diff, keyed by Accept."""

    def respond(request: httpx.Request) -> Any:
        if "diff" in request.headers.get("accept", ""):
            return SAMPLE_DIFF
        return PR_PAYLOAD

    fake.route("GET /repos/acme/widget/pulls/7", respond)


def route_threads(fake: FakeGitHub, nodes: list[dict[str, Any]]) -> None:
    fake.route(
        "POST /graphql",
        {
            "data": {
                "repository": {
                    "pullRequest": {
                        "reviewThreads": {
                            "pageInfo": {"hasNextPage": False, "endCursor": None},
                            "nodes": nodes,
                        }
                    }
                }
            }
        },
    )


def thread_node(**overrides: Any) -> dict[str, Any]:
    node = {
        "id": "PRRT_1",
        "isResolved": False,
        "isOutdated": False,
        "path": "src/app.py",
        "line": 11,
        "comments": {
            "totalCount": 1,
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
    return {**node, **overrides}


# ---- context gathering ---------------------------------------------------


async def test_get_pr_details_returns_metadata_and_commentable_lines(
    server: FastMCP, fake_github: FakeGitHub
) -> None:
    route_pull_request(fake_github)
    result = await call(server, "get_pr_details", repo_url=REPO_URL, pr_number=7)
    pr = result["pull_request"]
    assert result["ok"] is True
    assert pr["title"] == "Validate the request name"
    assert pr["head_sha"] == "abc123"
    assert [f["path"] for f in pr["diff"]["files"]] == ["src/app.py", "docs/readme.md"]
    assert pr["diff"]["files"][0]["hunks"][0]["added_lines"] == [11, 12, 13]


async def test_get_pr_details_can_prune_to_named_paths(
    server: FastMCP, fake_github: FakeGitHub
) -> None:
    route_pull_request(fake_github)
    result = await call(
        server, "get_pr_details", repo_url=REPO_URL, pr_number=7, paths=["src/app.py"]
    )
    assert [f["path"] for f in result["pull_request"]["diff"]["files"]] == ["src/app.py"]


async def test_get_pr_details_skips_the_diff_download_when_asked(
    server: FastMCP, fake_github: FakeGitHub
) -> None:
    route_pull_request(fake_github)
    result = await call(
        server, "get_pr_details", repo_url=REPO_URL, pr_number=7, include_diff=False
    )
    assert result["pull_request"]["diff"]["files"] == []
    assert len(fake_github.requests) == 1


async def test_read_repository_file_numbers_the_requested_range(
    server: FastMCP, fake_github: FakeGitHub
) -> None:
    fake_github.route("GET /repos/acme/widget/contents/src/app.py", FILE_BODY)
    result = await call(
        server,
        "read_repository_file",
        repo_url=REPO_URL,
        path="src/app.py",
        ref="abc123",
        start_line=5,
        end_line=7,
    )
    file = result["file"]
    assert file["total_lines"] == 20
    assert file["content"].splitlines() == ["5 | line 5", "6 | line 6", "7 | line 7"]
    assert fake_github.requests[0].url.params["ref"] == "abc123"


async def test_read_repository_file_clamps_an_overlong_range(
    server: FastMCP, fake_github: FakeGitHub
) -> None:
    fake_github.route("GET /repos/acme/widget/contents/src/app.py", FILE_BODY)
    result = await call(
        server, "read_repository_file", repo_url=REPO_URL, path="src/app.py", end_line=999
    )
    assert result["file"]["end_line"] == 20


async def test_a_bad_repository_url_returns_an_error_not_a_crash(
    server: FastMCP,
) -> None:
    result = await call(server, "get_pr_details", repo_url="nonsense", pr_number=7)
    assert result["ok"] is False
    assert "GitHub repository URL" in result["error"]


async def test_github_failures_surface_as_tool_errors(
    server: FastMCP, fake_github: FakeGitHub
) -> None:
    fake_github.route("GET /repos/acme/widget/pulls/7", {"message": "Not Found"}, 404)
    result = await call(server, "get_pr_details", repo_url=REPO_URL, pr_number=7)
    assert result["ok"] is False
    assert "404" in result["error"]


# ---- posting feedback ----------------------------------------------------


async def test_submit_review_comment_posts_one_review_with_inline_comments(
    server: FastMCP, fake_github: FakeGitHub
) -> None:
    route_pull_request(fake_github)
    route_threads(fake_github, [])
    fake_github.route(
        "POST /repos/acme/widget/pulls/7/reviews",
        {"id": 99, "html_url": "https://github.com/acme/widget/pull/7#pullrequestreview-99"},
    )
    result = await call(
        server,
        "submit_review_comment",
        repo_url=REPO_URL,
        pr_number=7,
        summary="Two notes below.",
        comments=[{"path": "src/app.py", "line": 12, "body": "Raise a 400 instead."}],
        event="REQUEST_CHANGES",
    )
    assert result["ok"] is True
    assert result["review"]["id"] == 99
    assert result["skipped"] == []
    body = fake_github.body()
    assert body["event"] == "REQUEST_CHANGES"
    assert body["comments"] == [
        {"path": "src/app.py", "line": 12, "side": "RIGHT", "body": "Raise a 400 instead."}
    ]


async def test_comments_outside_the_diff_are_skipped_not_posted(
    server: FastMCP, fake_github: FakeGitHub
) -> None:
    route_pull_request(fake_github)
    route_threads(fake_github, [])
    fake_github.route("POST /repos/acme/widget/pulls/7/reviews", {"id": 99})
    result = await call(
        server,
        "submit_review_comment",
        repo_url=REPO_URL,
        pr_number=7,
        summary="One note.",
        comments=[
            {"path": "src/app.py", "line": 12, "body": "valid"},
            {"path": "src/app.py", "line": 400, "body": "hallucinated line"},
            {"path": "untouched.py", "line": 3, "body": "untouched file"},
        ],
    )
    assert [c["line"] for c in result["posted"]] == [12]
    reasons = [s["reason"] for s in result["skipped"]]
    assert "not part of the diff" in reasons[0]
    assert "not among the files changed" in reasons[1]


async def test_duplicate_comments_on_open_threads_are_skipped(
    server: FastMCP, fake_github: FakeGitHub
) -> None:
    route_pull_request(fake_github)
    route_threads(fake_github, [thread_node()])
    fake_github.route("POST /repos/acme/widget/pulls/7/reviews", {"id": 99})
    result = await call(
        server,
        "submit_review_comment",
        repo_url=REPO_URL,
        pr_number=7,
        summary="Re-review after new commits.",
        comments=[
            {"path": "src/app.py", "line": 11, "body": "Guard against an empty name."},
            {"path": "src/app.py", "line": 13, "body": "New finding."},
        ],
    )
    assert [c["line"] for c in result["posted"]] == [13]
    assert result["skipped"][0]["reason"].startswith("An open review thread")


async def test_a_resolved_thread_does_not_block_a_new_comment(
    server: FastMCP, fake_github: FakeGitHub
) -> None:
    route_pull_request(fake_github)
    route_threads(fake_github, [thread_node(isResolved=True)])
    fake_github.route("POST /repos/acme/widget/pulls/7/reviews", {"id": 99})
    result = await call(
        server,
        "submit_review_comment",
        repo_url=REPO_URL,
        pr_number=7,
        comments=[{"path": "src/app.py", "line": 11, "body": "Still wrong."}],
    )
    assert [c["line"] for c in result["posted"]] == [11]


@pytest.mark.parametrize(
    "arguments, expected",
    [
        ({"event": "MERGE", "summary": "hi"}, "event must be one of"),
        ({}, "Provide a `summary`"),
    ],
)
async def test_submit_review_comment_validates_its_inputs(
    server: FastMCP, arguments: dict[str, Any], expected: str
) -> None:
    result = await call(
        server, "submit_review_comment", repo_url=REPO_URL, pr_number=7, **arguments
    )
    assert result["ok"] is False
    assert expected in result["error"]


# ---- closing the loop ----------------------------------------------------


async def test_list_review_comments_hides_resolved_threads_by_default(
    server: FastMCP, fake_github: FakeGitHub
) -> None:
    route_threads(fake_github, [thread_node(), thread_node(id="PRRT_2", isResolved=True)])
    result = await call(server, "list_review_comments", repo_url=REPO_URL, pr_number=7)
    assert result["count"] == 1
    assert result["resolved_count"] == 1
    assert result["threads"][0]["thread_id"] == "PRRT_1"


async def test_update_review_status_replies_then_resolves(
    server: FastMCP, fake_github: FakeGitHub
) -> None:
    calls: list[dict[str, Any]] = []

    def graphql(request: httpx.Request) -> Any:
        import json

        payload = json.loads(request.content)
        calls.append(payload)
        if "reviewThreads" in payload["query"]:
            return _threads_response([thread_node()])
        return {"data": {"resolveReviewThread": {"thread": {"id": "PRRT_1", "isResolved": True}}}}

    fake_github.route("POST /graphql", graphql)
    fake_github.route("POST /repos/acme/widget/pulls/7/comments/555/replies", {"id": 1})
    result = await call(
        server,
        "update_review_status",
        repo_url=REPO_URL,
        pr_number=7,
        thread_id="PRRT_1",
        status="resolved",
        note="Fixed in abc123, thanks.",
    )
    assert result["status"] == "resolved"
    assert result["note_posted"] is True
    assert result["path"] == "src/app.py"
    assert calls[-1]["variables"] == {"threadId": "PRRT_1"}


async def test_update_review_status_can_reopen_a_thread(
    server: FastMCP, fake_github: FakeGitHub
) -> None:
    def graphql(request: httpx.Request) -> Any:
        import json

        if "reviewThreads" in json.loads(request.content)["query"]:
            return _threads_response([thread_node(isResolved=True)])
        return {
            "data": {"unresolveReviewThread": {"thread": {"id": "PRRT_1", "isResolved": False}}}
        }

    fake_github.route("POST /graphql", graphql)
    result = await call(
        server,
        "update_review_status",
        repo_url=REPO_URL,
        pr_number=7,
        thread_id="PRRT_1",
        status="needs_work",
    )
    assert result["status"] == "needs_work"
    assert result["note_posted"] is False


async def test_update_review_status_rejects_an_unknown_thread(
    server: FastMCP, fake_github: FakeGitHub
) -> None:
    route_threads(fake_github, [thread_node()])
    result = await call(
        server,
        "update_review_status",
        repo_url=REPO_URL,
        pr_number=7,
        thread_id="PRRT_missing",
        status="resolved",
    )
    assert result["ok"] is False
    assert "list_review_comments" in result["error"]


def _threads_response(nodes: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "data": {
            "repository": {
                "pullRequest": {
                    "reviewThreads": {
                        "pageInfo": {"hasNextPage": False, "endCursor": None},
                        "nodes": nodes,
                    }
                }
            }
        }
    }
