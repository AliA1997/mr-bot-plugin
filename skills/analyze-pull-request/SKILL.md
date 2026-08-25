---
name: analyze-pull-request
description: Analyze a GitHub pull request diff for bugs, security issues, and style inconsistencies using the mr-bot MCP server. Use when asked what changed in a PR, whether a PR is safe to merge, or to find problems in a branch before commenting.
---

# Analyze Pull Request

Use the `get_pr_details` and `read_repository_file` tools from the `mr-bot` MCP server
to turn a diff into a short list of concrete, defensible findings.

## When to Use
Use this skill when the user asks what a PR changes, whether it is safe to merge, or
for a critique of a branch — including the read-only case where nothing gets posted.

## How to Use

Call `get_pr_details` with the repository URL and PR number. It returns:
- `title`, `body`, `base_ref`, `head_ref`, `head_sha` — what the author set out to do.
- `diff.files[]` — each with `path`, `status`, `additions`, `deletions`, and `hunks`.
- `commentable_lines` on every file — the **only** line numbers GitHub accepts an
  inline comment on. Any finding you intend to post must land on one of them.
- `diff.truncated` — the diff hit the byte budget. Re-call with `paths=[...]` to fetch
  the remaining files a few at a time.

Read the PR description first, then the diff. When a hunk alone cannot settle a
question — the rest of a function, an import, a caller, the definition of a helper —
call `read_repository_file` with `ref` set to the PR's `head_sha`, so you read the code
as the PR leaves it rather than as `main` has it.

## What to Look For
Rank findings by what actually costs the team something:

1. **Correctness** — null and index errors, inverted conditions, off-by-one, unhandled
   error paths, `await` that was dropped, resources never closed.
2. **Security** — unvalidated input reaching a query or shell, secrets in source,
   authorization checks that the change removed or bypassed.
3. **Data and API contracts** — migrations without a rollback, response shapes that
   change under existing clients, defaults that silently reinterpret stored data.
4. **Project standards** — the conventions in this repo's own `CLAUDE.md`, README, or
   neighbouring files. Cite the local pattern, not a generic style rule.
5. **Tests** — new behaviour with no test, or a test changed to match a bug.

## Staying Honest
- Only claim a problem in code the diff actually contains. If you have not read the
  line, do not describe it.
- Skip pure formatting, import ordering, and renames that change no behaviour.
- Silence is a valid result. A clean PR gets an approval, not invented nitpicks.

## Example

User: "What's wrong with PR #12 on https://github.com/AliA1997/alsaqr-meetup?"

1. `get_pr_details` → 4 files; `api/handlers.py` has the only logic change.
2. Line 87 dereferences `user.profile` right after an optional lookup.
3. `read_repository_file` at `head_sha` confirms `find_user` returns `None` on a miss.
4. Report one finding: null dereference at `api/handlers.py:87`, with the fix.
