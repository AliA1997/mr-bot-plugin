"""Shared fixtures: a fake GitHub transport so tests never touch the network."""

from __future__ import annotations

import json
from typing import Any, Callable

import httpx
import pytest

from mr_bot.config import Settings, get_settings
from mr_bot.github_integration import GitHubClient

SAMPLE_DIFF = """diff --git a/src/app.py b/src/app.py
index 1111111..2222222 100644
--- a/src/app.py
+++ b/src/app.py
@@ -10,7 +10,8 @@ def handler(request):
     name = request.get("name")
-    return greet(name)
+    if not name:
+        raise ValueError("name required")
+    return greet(name)

 def greet(n):
diff --git a/docs/readme.md b/docs/readme.md
new file mode 100644
--- /dev/null
+++ b/docs/readme.md
@@ -0,0 +1,2 @@
+# Docs
+Hello
"""

PR_PAYLOAD = {
    "number": 7,
    "title": "Validate the request name",
    "state": "open",
    "draft": False,
    "user": {"login": "contributor"},
    "base": {"ref": "main"},
    "head": {"ref": "feature/validate", "sha": "abc123"},
    "html_url": "https://github.com/acme/widget/pull/7",
    "updated_at": "2026-08-24T12:00:00Z",
    "body": "Adds validation.",
    "changed_files": 2,
    "additions": 5,
    "deletions": 1,
    "mergeable_state": "clean",
}


@pytest.fixture(autouse=True)
def settings(monkeypatch: pytest.MonkeyPatch) -> Settings:
    """Point every test at a token-bearing, small-budget configuration."""
    monkeypatch.setenv("GITHUB_TOKEN", "test-token")
    monkeypatch.setenv("MR_BOT_LOGIN", "mr-bot")
    get_settings.cache_clear()
    yield get_settings()
    get_settings.cache_clear()


class FakeGitHub:
    """Records requests and replies from a routing table keyed by `METHOD path`."""

    def __init__(self) -> None:
        self.routes: dict[str, Any] = {}
        self.requests: list[httpx.Request] = []

    def route(self, key: str, payload: Any, status: int = 200) -> None:
        self.routes[key] = (payload, status)

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        key = f"{request.method} {request.url.path}"
        payload, status = self.routes.get(key, ({"message": f"no route for {key}"}, 404))
        if callable(payload):
            payload = payload(request)
        if isinstance(payload, str):
            return httpx.Response(status, text=payload)
        return httpx.Response(status, json=payload)

    def body(self, index: int = -1) -> dict[str, Any]:
        return json.loads(self.requests[index].content)


@pytest.fixture
def fake_github() -> FakeGitHub:
    return FakeGitHub()


@pytest.fixture
def client_factory(
    fake_github: FakeGitHub, settings: Settings
) -> Callable[[], Any]:
    """Build a GitHubClient wired to the fake transport."""

    def build() -> GitHubClient:
        transport = httpx.MockTransport(fake_github.handler)
        http = httpx.AsyncClient(transport=transport)
        return GitHubClient(http, settings)

    return build


@pytest.fixture
def server(monkeypatch: pytest.MonkeyPatch, client_factory: Callable[[], Any]):
    """An MR Bot server whose tools talk to the fake transport."""
    from contextlib import asynccontextmanager

    from mr_bot.main import create_server
    from mr_bot.tools import comments, pull_requests, review_status

    @asynccontextmanager
    async def fake_client(_settings: Any = None):
        client = client_factory()
        try:
            yield client
        finally:
            await client._http.aclose()

    for module in (pull_requests, comments, review_status):
        monkeypatch.setattr(module, "github_client", fake_client)
    return create_server()
