"""Turn GitHub's unified diff text into structures an LLM can navigate."""

from __future__ import annotations

import re

from .schema import DiffHunk, DiffSummary, FileDiff

HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
GIT_HEADER_RE = re.compile(r"^diff --git a/(?P<old>.+?) b/(?P<new>.+)$")


def parse_diff(diff_text: str, max_bytes: int | None = None) -> DiffSummary:
    """Parse a unified diff, dropping whole trailing files if it exceeds `max_bytes`."""
    text, truncated = _truncate_at_file_boundary(diff_text or "", max_bytes)
    files = [_parse_file_block(block) for block in _split_file_blocks(text)]
    return DiffSummary(
        files=files,
        total_additions=sum(f.additions for f in files),
        total_deletions=sum(f.deletions for f in files),
        truncated=truncated,
    )


def _truncate_at_file_boundary(text: str, max_bytes: int | None) -> tuple[str, bool]:
    """Keep as many complete file blocks as fit — a half-parsed file helps nobody."""
    if max_bytes is None or len(text.encode()) <= max_bytes:
        return text, False
    kept: list[str] = []
    size = 0
    for block in _split_file_blocks(text):
        block_text = "\n".join(block)
        size += len(block_text.encode()) + 1
        if size > max_bytes and kept:
            break
        kept.append(block_text)
    return "\n".join(kept), True


def _split_file_blocks(text: str) -> list[list[str]]:
    """Group diff lines into one list per `diff --git` header."""
    blocks: list[list[str]] = []
    for line in text.splitlines():
        if line.startswith("diff --git "):
            blocks.append([line])
        elif blocks:
            blocks[-1].append(line)
    return blocks


def _parse_file_block(lines: list[str]) -> FileDiff:
    """Build one FileDiff from its header lines plus every `@@` hunk."""
    file_diff = _file_diff_from_headers(lines)
    header: str | None = None
    body: list[str] = []
    for line in lines:
        if line.startswith("@@"):
            _append_hunk(file_diff, header, body)
            header, body = line, []
        elif header is not None and not line.startswith("diff --git "):
            body.append(line)
    _append_hunk(file_diff, header, body)
    file_diff.additions = sum(len(h.added_lines) for h in file_diff.hunks)
    file_diff.deletions = sum(len(h.removed_lines) for h in file_diff.hunks)
    return file_diff


def _file_diff_from_headers(lines: list[str]) -> FileDiff:
    """Read path and status out of the git extended header lines."""
    match = GIT_HEADER_RE.match(lines[0])
    old_path = match["old"] if match else ""
    new_path = match["new"] if match else ""
    status = "modified"
    previous_path = None
    for line in lines[1:]:
        if line.startswith("new file mode"):
            status = "added"
        elif line.startswith("deleted file mode"):
            status = "removed"
        elif line.startswith("rename from "):
            status, previous_path = "renamed", line.removeprefix("rename from ")
        elif line.startswith("rename to "):
            new_path = line.removeprefix("rename to ")
        elif line.startswith("Binary files "):
            status = "binary"
        elif line.startswith("+++ b/"):
            new_path = line.removeprefix("+++ b/")
        elif line.startswith("@@"):
            break
    path = new_path or old_path
    return FileDiff(path=path, previous_path=previous_path, status=status)


def _append_hunk(file_diff: FileDiff, header: str | None, body: list[str]) -> None:
    """Attach a parsed hunk, resolving every changed line to a file line number."""
    if header is None:
        return
    match = HUNK_RE.match(header)
    if not match:
        return
    old_line, new_line = int(match[1]), int(match[3])
    added: list[int] = []
    removed: list[int] = []
    for line in body:
        marker = line[:1]
        if marker == "+":
            added.append(new_line)
            new_line += 1
        elif marker == "-":
            removed.append(old_line)
            old_line += 1
        elif marker != "\\":
            old_line += 1
            new_line += 1
    file_diff.hunks.append(
        DiffHunk(
            header=header,
            old_start=int(match[1]),
            old_lines=int(match[2] or 1),
            new_start=int(match[3]),
            new_lines=int(match[4] or 1),
            content="\n".join([header, *body]),
            added_lines=added,
            removed_lines=removed,
        )
    )
