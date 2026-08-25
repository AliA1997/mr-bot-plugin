---
name: resolve-review-comment
description: Check whether pull request review threads have been addressed by new commits and mark them resolved or still needing work, using the mr-bot MCP server. Use when re-reviewing a PR after changes, or when asked which review comments are still outstanding.
---

# Resolve Review Comment

Use `list_review_comments` and `update_review_status` from the `mr-bot` MCP server to
close the loop on feedback that has already been given.

## When to Use
Use this skill when a PR has new commits since the last review, when the user asks
what is still outstanding, or when they say a comment has been addressed.

## How to Use

1. Call `list_review_comments` with the repository URL and PR number. Each thread
   carries a `thread_id`, its `path` and `line`, the original `body`, and two flags:
   - `is_resolved` — already closed; leave it alone.
   - `is_outdated` — the code under it has changed since. These are your candidates.
2. For each open thread, **verify before resolving**. Call `read_repository_file` on
   the thread's `path` with `ref` set to the PR's current `head_sha`, and read the code
   as it now stands. Ask whether the change actually fixes what the thread raised.
3. Call `update_review_status`:
   - `status="resolved"` when the current code satisfies the original comment.
   - `status="needs_work"` to reopen a thread that was closed prematurely.
   - `note="..."` posts a short reply to the thread first — worth doing when it is not
     obvious which commit addressed it.

## Resolve Only on Evidence
- Never resolve because the line moved, the file was reformatted, or the thread went
  outdated. `is_outdated` means the code changed, not that it was fixed.
- A partial fix stays open. Reply saying which part still stands.
- If the author fixed it a different way than you suggested and it works, resolve it.
  The point was the problem, not your particular fix.
- If you cannot tell, leave the thread open and say so. An unresolved thread costs a
  glance; a wrongly resolved one hides a real bug.

## Example

User: "I pushed a fix — can you re-check PR #12?"

1. `list_review_comments` → one open thread at `api/handlers.py:87`, now `is_outdated`.
2. `get_pr_details` → `head_sha` is `9f2c1ab`.
3. `read_repository_file(path="api/handlers.py", ref="9f2c1ab")` → the handler now
   returns early when the lookup misses.
4. `update_review_status(thread_id=..., status="resolved", note="Fixed by the early
   return in 9f2c1ab — thanks.")`
5. Tell the user: 1 thread resolved, none outstanding.
