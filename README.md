# MR Bot Plugin

A Claude Code plugin that reviews GitHub pull requests. Give it a repository URL; it
reads the diff between the branch being merged and its target, posts inline comments on
the exact lines that need changing, and resolves those threads once a later commit
fixes them.

The plugin bundles skills plus the `mr-bot` MCP server that backs them.

## Skills
- **Review Pull Request** — the full cycle: find the PR, analyze, comment, resolve.
- **Analyze Pull Request** — read the diff and produce concrete findings.
- **Create Review Comment** — post feedback on specific lines as one GitHub review.
- **Resolve Review Comment** — verify a fix landed, then close the thread.

## MCP Tools
The `mr-bot` server exposes six tools:

| Tool | Purpose |
| --- | --- |
| `list_pull_requests` | Validate a repo URL and list its active PRs |
| `get_pr_details` | PR metadata plus the parsed diff, with commentable line numbers |
| `read_repository_file` | Numbered file contents at any ref, for context around a hunk |
| `list_review_comments` | Existing review threads, their ids, and resolution state |
| `submit_review_comment` | Post inline comments and a summary as a single review |
| `update_review_status` | Resolve a thread, or reopen one as still needing work |

## Setup

**1. Install the dependencies** (Python 3.13+):

```bash
pip install -e .          # add [dev] for the test suite
```

**2. Add a GitHub token.** Copy `.env.example` to `.env` and set `GITHUB_TOKEN` to a
token with `repo` scope, or a fine-grained token with *Pull requests: read & write*.
Set `MR_BOT_LOGIN` to the token's account so the bot can tell its own threads from
everyone else's and never posts the same comment twice.

**3. Connect the server.** Install the plugin from this directory as a local
marketplace, which registers both the MCP server and the four skills:

```
/plugin marketplace add c:/Users/devmt/projects/mr-bot-plugin
/plugin install mr-bot-plugin@mr-bot-marketplace
```

The bundled `.mcp.json` needs no paths because `pip install -e .` puts `mr_bot` on the
interpreter's path:

```json
{
    "mcpServers": {
        "mr-bot": { "command": "python", "args": ["-m", "mr_bot.main"] }
    }
}
```

Use `.mcp.json.example` instead if you would rather pass the token through the MCP
config than keep a `.env` file.

## Usage

```
> Review the open PRs on https://github.com/AliA1997/alsaqr-meetup
> Review PR #12 on that repo and request changes if anything is broken
> I pushed a fix — re-check PR #12 and resolve what's done
```

## How It Works

1. **Ingestion** — a GitHub URL in any form (`https`, SSH, `owner/repo`, or a `/pull/N`
   link) is parsed into an `owner/repo` pair and validated against the API.
2. **Context gathering** — the PR diff is fetched as unified diff text and parsed into
   per-file hunks. Every changed line is resolved to its line number in the *new* file,
   which is what GitHub requires to anchor an inline comment.
3. **Analysis** — Claude Code reads the diff, then pulls whole files at the PR's
   `head_sha` only where a hunk is not enough to judge the change.
4. **Action** — findings go out as one review. Comments on lines outside the diff, or
   duplicating an open thread, are rejected before the API call and returned in
   `skipped` with the reason.
5. **Resolution** — on a re-review, threads are checked against the current code and
   resolved only when the fix is actually there.

### Guardrails
- **Context pruning** — diffs are capped at `MR_BOT_MAX_DIFF_BYTES` (200 KB) and files
  at `MR_BOT_MAX_FILE_BYTES` (100 KB), truncating on whole-file boundaries so a partial
  file never reaches the model. `get_pr_details(paths=[...])` fetches the rest in
  batches.
- **Rate limits** — 429s and 5xx are retried with backoff that honours `Retry-After`
  and `X-RateLimit-Reset`, capped at 60 seconds.
- **Hallucination guard** — a comment on a line that is not in the diff is refused
  rather than posted at the wrong place or silently dropped by GitHub.
- **No duplicate comments** — re-reviewing a PR after new commits skips anything an
  open thread already covers.
- **Errors as data** — every tool returns `{"ok": false, "error": "..."}` instead of
  raising, so the agent can correct itself mid-review.

## Layout

```
.claude-plugin/plugin.json   Plugin manifest
.mcp.json                    MCP server wiring
skills/                      The four review skills
src/mr_bot/
    main.py                  FastMCP server entry point
    config.py                Environment-backed settings
    schema.py                Pydantic models for PRs, diffs, and feedback
    diff_parser.py           Unified diff -> structured hunks and line numbers
    github_integration.py    Async REST + GraphQL client with backoff
    tools/                   The six tool definitions
tests/                       Unit and integration tests against a mocked API
```

## Tests

```bash
pip install -e ".[dev]"
pytest
```

The suite mocks the GitHub API end to end — no network and no token needed. It covers
diff parsing and line-number mapping, URL and comment validation, retry and backoff
behaviour, and each tool driven through the MCP `call_tool` path.

To inspect the tools by hand:

```bash
PYTHONPATH=src npx @modelcontextprotocol/inspector python -m mr_bot.main
```
