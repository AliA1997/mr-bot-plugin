---
name: create-review-comment
description: Post pull request review feedback as inline GitHub comments on specific lines using the mr-bot MCP server. Use when asked to comment on a PR, leave review feedback, request changes, or approve a pull request.
---

# Create Review Comment

Use the `submit_review_comment` tool from the `mr-bot` MCP server to turn findings from
[analyze-pull-request](../analyze-pull-request/SKILL.md) into inline GitHub comments.

## When to Use
Use this skill when the user asks you to comment on a PR, leave feedback, request
changes, or approve — anything that writes to the pull request.

## How to Use

Send **one** call per review pass. Batching keeps GitHub's notifications to a single
review instead of one email per comment.

```
submit_review_comment(
  repo_url    = "https://github.com/owner/repo",
  pr_number   = 12,
  summary     = "Two blocking issues, both in the request handler.",
  comments    = [
    {"path": "api/handlers.py", "line": 87, "body": "..."},
    {"path": "api/handlers.py", "line": 94, "body": "...", "start_line": 92}
  ],
  event       = "REQUEST_CHANGES"
)
```

- `line` is the line in the **new** version of the file, and must appear in that
  file's `commentable_lines` from `get_pr_details`.
- `start_line` spans a range; omit it for a single line.
- `side` defaults to `RIGHT` (the new version). Use `LEFT` only to comment on a line
  the PR deleted.
- `event` is `COMMENT`, `REQUEST_CHANGES`, or `APPROVE`.

Check the `skipped` array in the response. The tool refuses to post a comment whose
line is not in the diff, or that repeats an open thread, and tells you which and why.
A skipped comment is a signal your line number was wrong — re-read the diff and fix
the line rather than forcing it through.

## Writing the Comment
Each comment should stand on its own:

1. **State the problem**, not a preference. "`user` is `None` when the lookup misses,
   so `.profile` raises `AttributeError`."
2. **Say when it bites.** The input, state, or path that triggers it.
3. **Offer the fix** as a GitHub suggestion block when it is a small, literal edit:

   ````
   ```suggestion
       if user is None:
           raise NotFound("user")
   ```
   ````

   The suggested lines replace exactly the lines the comment covers, so the
   indentation must match the file.

Keep it to a few sentences. No preamble, no praise sandwich, no restating the diff.

## Example

User: "Leave review comments on PR #12."

1. Analysis found a null dereference at `api/handlers.py:87`.
2. Confirm 87 is in `commentable_lines` for that file.
3. One `submit_review_comment` call, `event="REQUEST_CHANGES"`, with a suggestion block.
4. Response shows `posted: 1, skipped: []` — report the review URL to the user.
