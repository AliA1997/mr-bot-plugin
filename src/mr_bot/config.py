"""Runtime configuration, loaded once from the environment."""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv
from pydantic import BaseModel, Field

# The server runs with the *reviewed* project as its working directory, so look for a
# .env there first, then fall back to the one shipped beside this package.
load_dotenv()
load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)

DEFAULT_API_URL = "https://api.github.com"
DEFAULT_GRAPHQL_URL = "https://api.github.com/graphql"


class Settings(BaseModel):
    """Everything the bot needs to talk to GitHub, with safe defaults."""

    github_token: str = Field(default="", description="PAT with `repo` scope.")
    api_url: str = Field(default=DEFAULT_API_URL)
    graphql_url: str = Field(default=DEFAULT_GRAPHQL_URL)
    bot_login: str = Field(default="", description="Login whose comments are ours.")
    max_diff_bytes: int = Field(default=200_000, gt=0)
    max_file_bytes: int = Field(default=100_000, gt=0)
    request_timeout: float = Field(default=30.0, gt=0)
    max_retries: int = Field(default=4, ge=0)

    @property
    def has_token(self) -> bool:
        return bool(self.github_token)


def _env_int(name: str, fallback: int) -> int:
    raw = os.getenv(name)
    return int(raw) if raw and raw.isdigit() else fallback


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Build settings from the environment; cached for the server's lifetime."""
    api_url = os.getenv("GITHUB_API_URL", DEFAULT_API_URL).rstrip("/")
    graphql_url = os.getenv("GITHUB_GRAPHQL_URL") or _derive_graphql_url(api_url)
    return Settings(
        github_token=os.getenv("GITHUB_TOKEN", ""),
        api_url=api_url,
        graphql_url=graphql_url,
        bot_login=os.getenv("MR_BOT_LOGIN", ""),
        max_diff_bytes=_env_int("MR_BOT_MAX_DIFF_BYTES", 200_000),
        max_file_bytes=_env_int("MR_BOT_MAX_FILE_BYTES", 100_000),
    )


def _derive_graphql_url(api_url: str) -> str:
    """GitHub.com uses a separate host; Enterprise swaps /api/v3 for /api/graphql."""
    if api_url == DEFAULT_API_URL:
        return DEFAULT_GRAPHQL_URL
    return api_url.removesuffix("/api/v3") + "/api/graphql"
