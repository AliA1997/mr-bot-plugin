"""Async GitHub wrapper: diffs, file contents, review comments, thread resolution."""

from __future__ import annotations

import asyncio
import random
import time
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

import httpx

from .config import Settings, get_settings
from .schema import PullRequestSummary, RepoRef, ReviewCommentInput, ReviewThread

DIFF_ACCEPT = "application/vnd.github.v3.diff"
RAW_ACCEPT = "application/vnd.github.raw"
JSON_ACCEPT = "application/vnd.github+json"
RETRY_STATUSES = frozenset({403, 429, 500, 502, 503, 504})
MAX_BACKOFF_SECONDS = 60.0

REVIEW_THREADS_QUERY = """
query($owner:String!, $name:String!, $number:Int!, $cursor:String) {
  repository(owner:$owner, name:$name) {
    pullRequest(number:$number) {
      reviewThreads(first:50, after:$cursor) {
        pageInfo { hasNextPage endCursor }
        nodes {
          id isResolved isOutdated path line
          comments(first:1) {
            totalCount
            nodes { databaseId body url author { login } }
          }
        }
      }
    }
  }
}
"""

THREAD_MUTATION = """
mutation($threadId:ID!) {
  %s(input:{threadId:$threadId}) { thread { id isResolved } }
}
"""


class GitHubError(RuntimeError):
    """A GitHub call failed in a way the agent should see and reason about."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class GitHubClient:
    """Thin async wrapper around the REST and GraphQL APIs."""

    def __init__(self, http: httpx.AsyncClient, settings: Settings) -> None:
        self._http = http
        self._settings = settings

    # ---- transport -------------------------------------------------------

    async def _send(
        self, method: str, url: str, accept: str, **kwargs: Any
    ) -> httpx.Response:
        """Send one request, backing off on rate limits and transient 5xx."""
        headers = {"Accept": accept, **kwargs.pop("headers", {})}
        retries = self._settings.max_retries
        last_error = ""
        for attempt in range(retries + 1):
            response = await self._http.request(method, url, headers=headers, **kwargs)
            if response.status_code < 400:
                return response
            last_error = _error_message(response)
            if response.status_code not in RETRY_STATUSES or attempt == retries:
                raise GitHubError(last_error, response.status_code)
            await asyncio.sleep(_backoff_seconds(response, attempt))
        raise GitHubError(last_error)

    async def rest(
        self, method: str, path: str, accept: str = JSON_ACCEPT, **kwargs: Any
    ) -> httpx.Response:
        url = f"{self._settings.api_url}{path}"
        return await self._send(method, url, accept, **kwargs)

    async def graphql(self, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        """Run a GraphQL document and surface `errors` as exceptions."""
        response = await self._send(
            "POST",
            self._settings.graphql_url,
            JSON_ACCEPT,
            json={"query": query, "variables": variables},
        )
        payload = response.json()
        if payload.get("errors"):
            messages = "; ".join(e.get("message", "?") for e in payload["errors"])
            raise GitHubError(f"GraphQL error: {messages}")
        return payload.get("data") or {}

    async def paginate(
        self, path: str, params: dict[str, Any], limit: int
    ) -> list[dict[str, Any]]:
        """Walk `page`-style pagination until `limit` items or the last page."""
        items: list[dict[str, Any]] = []
        page = 1
        while len(items) < limit:
            per_page = min(100, limit - len(items))
            query = {**params, "per_page": per_page, "page": page}
            batch = (await self.rest("GET", path, params=query)).json()
            if not isinstance(batch, list) or not batch:
                break
            items.extend(batch)
            if len(batch) < per_page:
                break
            page += 1
        return items[:limit]

    # ---- pull requests ---------------------------------------------------

    async def list_pull_requests(
        self, repo: RepoRef, state: str = "open", limit: int = 30
    ) -> list[PullRequestSummary]:
        raw = await self.paginate(
            f"/repos/{repo.slug}/pulls",
            {"state": state, "sort": "updated", "direction": "desc"},
            limit,
        )
        return [_to_summary(item) for item in raw]

    async def get_pull_request(self, repo: RepoRef, number: int) -> dict[str, Any]:
        response = await self.rest("GET", f"/repos/{repo.slug}/pulls/{number}")
        return response.json()

    async def get_pull_request_diff(self, repo: RepoRef, number: int) -> str:
        response = await self.rest(
            "GET", f"/repos/{repo.slug}/pulls/{number}", accept=DIFF_ACCEPT
        )
        return response.text

    async def get_file(self, repo: RepoRef, path: str, ref: str | None = None) -> str:
        params = {"ref": ref} if ref else {}
        clean_path = path.lstrip("/")
        response = await self.rest(
            "GET",
            f"/repos/{repo.slug}/contents/{clean_path}",
            accept=RAW_ACCEPT,
            params=params,
        )
        return response.text

    # ---- review feedback -------------------------------------------------

    async def create_review(
        self,
        repo: RepoRef,
        number: int,
        body: str,
        event: str,
        comments: list[ReviewCommentInput],
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"body": body, "event": event}
        if comments:
            payload["comments"] = [_to_comment_payload(c) for c in comments]
        response = await self.rest(
            "POST", f"/repos/{repo.slug}/pulls/{number}/reviews", json=payload
        )
        return response.json()

    async def reply_to_comment(
        self, repo: RepoRef, number: int, comment_id: int, body: str
    ) -> dict[str, Any]:
        response = await self.rest(
            "POST",
            f"/repos/{repo.slug}/pulls/{number}/comments/{comment_id}/replies",
            json={"body": body},
        )
        return response.json()

    async def list_review_threads(
        self, repo: RepoRef, number: int
    ) -> list[ReviewThread]:
        """Page through GraphQL review threads — the only source of thread ids."""
        threads: list[ReviewThread] = []
        cursor: str | None = None
        while True:
            variables = {
                "owner": repo.owner,
                "name": repo.repo,
                "number": number,
                "cursor": cursor,
            }
            data = await self.graphql(REVIEW_THREADS_QUERY, variables)
            page = data["repository"]["pullRequest"]["reviewThreads"]
            threads.extend(_to_thread(node) for node in page["nodes"])
            if not page["pageInfo"]["hasNextPage"]:
                return threads
            cursor = page["pageInfo"]["endCursor"]

    async def set_thread_resolution(self, thread_id: str, resolved: bool) -> bool:
        """Resolve or reopen a review thread and report its new state."""
        field = "resolveReviewThread" if resolved else "unresolveReviewThread"
        data = await self.graphql(THREAD_MUTATION % field, {"threadId": thread_id})
        return bool(data[field]["thread"]["isResolved"])


@asynccontextmanager
async def github_client(
    settings: Settings | None = None,
) -> AsyncIterator[GitHubClient]:
    """Open a configured client; raises early when no token is present."""
    resolved = settings or get_settings()
    if not resolved.has_token:
        raise GitHubError(
            "GITHUB_TOKEN is not set. Copy .env.example to .env and add a token."
        )
    headers = {
        "Authorization": f"Bearer {resolved.github_token}",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "mr-bot-plugin",
    }
    async with httpx.AsyncClient(
        headers=headers, timeout=resolved.request_timeout
    ) as http:
        yield GitHubClient(http, resolved)


# ---- module helpers ------------------------------------------------------


def _backoff_seconds(response: httpx.Response, attempt: int) -> float:
    """Honour Retry-After / X-RateLimit-Reset, else exponential backoff with jitter."""
    retry_after = response.headers.get("retry-after", "")
    if retry_after.isdigit():
        return min(float(retry_after), MAX_BACKOFF_SECONDS)
    reset = response.headers.get("x-ratelimit-reset", "")
    exhausted = response.headers.get("x-ratelimit-remaining") == "0"
    if exhausted and reset.isdigit():
        wait = float(reset) - time.time()
        if wait > 0:
            return min(wait, MAX_BACKOFF_SECONDS)
    return min(2.0**attempt + random.random(), MAX_BACKOFF_SECONDS)


def _error_message(response: httpx.Response) -> str:
    try:
        body = response.json()
        detail = body.get("message") or str(body)
    except ValueError:
        detail = response.text[:200]
    return f"GitHub returned {response.status_code}: {detail}"


def _to_summary(item: dict[str, Any]) -> PullRequestSummary:
    head = item.get("head") or {}
    return PullRequestSummary(
        number=item["number"],
        title=item.get("title", ""),
        state=item.get("state", ""),
        draft=bool(item.get("draft")),
        author=(item.get("user") or {}).get("login", ""),
        base_ref=(item.get("base") or {}).get("ref", ""),
        head_ref=head.get("ref", ""),
        head_sha=head.get("sha", ""),
        url=item.get("html_url", ""),
        updated_at=item.get("updated_at", ""),
    )


def _to_thread(node: dict[str, Any]) -> ReviewThread:
    comments = node.get("comments") or {}
    nodes = comments.get("nodes") or [{}]
    first = nodes[0]
    return ReviewThread(
        thread_id=node["id"],
        comment_id=first.get("databaseId"),
        path=node.get("path") or "",
        line=node.get("line"),
        author=(first.get("author") or {}).get("login", ""),
        body=first.get("body", ""),
        is_resolved=bool(node.get("isResolved")),
        is_outdated=bool(node.get("isOutdated")),
        reply_count=max(0, comments.get("totalCount", 0) - 1),
        url=first.get("url", ""),
    )


def _to_comment_payload(comment: ReviewCommentInput) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "path": comment.path,
        "line": comment.line,
        "side": comment.side,
        "body": comment.body,
    }
    if comment.start_line and comment.start_line != comment.line:
        payload["start_line"] = comment.start_line
        payload["start_side"] = comment.side
    return payload
