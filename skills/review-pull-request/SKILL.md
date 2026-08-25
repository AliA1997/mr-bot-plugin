---
name: review-pull-request
description: Run a full review cycle on a GitHub pull request - gather the diff, analyze it, post inline comments, and resolve threads that are already fixed. Use when the user gives a GitHub repository or pull request URL and asks for a review, or asks what a PR needs before it can merge.
---

# Review Pull Request

Drive a complete review cycle with the `mr-bot` MCP server. This skill sequences the
other three: [analyze-pull-request](../analyze-pull-request/SKILL.md),
[create-review-comment](../create-review-comment/SKILL.md), and
[resolve-review-comment](../resolve-review-comment/SKILL.md).

## When to Use
Use this skill when the user supplies a GitHub project URL and wants a PR reviewed,
re-reviewed after new commits, or checked for what still blocks a merge.

## How to Use

1. **Locate the PR.** Call `list_pull_requests` with the repository URL. If the user
   named a PR number, skip straight to it; otherwise show the open PRs and ask which
   one. A URL like `.../pull/12` already tells you both the repo and the number.
2. **Check prior state.** Call `list_review_comments`. Anything open here was already
   raised — never say it twice. This is what makes a re-review cheap.
3. **Gather context.** Call `get_pr_details`, then follow
   [analyze-pull-request](../analyze-pull-request/SKILL.md) to read the diff and pull
   extra file context where a hunk is not enough.
4. **Resolve what got fixed.** For each open thread, follow
   [resolve-review-comment](../resolve-review-comment/SKILL.md) before adding new
   feedback. A PR that fixed everything should end with no open threads.
5. **Post new findings.** Follow
   [create-review-comment](../create-review-comment/SKILL.md) to send everything in a
   single `submit_review_comment` call.
6. **Report back.** Tell the user what you posted, what you resolved, and what you
   deliberately skipped.

## Choosing the Review Event
- `APPROVE` — nothing blocking; minor notes at most.
- `REQUEST_CHANGES` — at least one correctness, security, or data-loss finding.
- `COMMENT` — observations only, or you could not verify enough to judge.

## Example

User: "Review the open PRs on https://github.com/AliA1997/alsaqr-meetup"

1. `list_pull_requests` → two open PRs; ask which, or take the one the user names.
2. `list_review_comments` → one open thread from a previous pass.
3. `get_pr_details` → 6 files changed; read the two with real logic changes.
4. That open thread's line now has a null check → `update_review_status` to `resolved`.
5. Two new findings → one `submit_review_comment` call with `REQUEST_CHANGES`.
6. Summarise: 1 resolved, 2 new comments, 4 files skipped as formatting-only.
