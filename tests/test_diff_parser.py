"""Unit tests for the diff processor — the line numbers everything else depends on."""

from __future__ import annotations

from mr_bot.diff_parser import parse_diff

from .conftest import SAMPLE_DIFF


def test_parses_every_file_block() -> None:
    summary = parse_diff(SAMPLE_DIFF)
    assert [f.path for f in summary.files] == ["src/app.py", "docs/readme.md"]
    assert summary.total_additions == 5
    assert summary.total_deletions == 1
    assert summary.truncated is False


def test_added_lines_map_to_new_file_line_numbers() -> None:
    app = parse_diff(SAMPLE_DIFF).files[0]
    # Hunk starts at new line 10; one context line precedes the additions.
    assert app.commentable_lines == [11, 12, 13]
    assert app.hunks[0].removed_lines == [11]
    assert app.hunks[0].new_start == 10


def test_detects_added_files() -> None:
    docs = parse_diff(SAMPLE_DIFF).files[1]
    assert docs.status == "added"
    assert docs.commentable_lines == [1, 2]
    assert docs.deletions == 0


def test_detects_renames_and_binaries() -> None:
    diff = (
        "diff --git a/old.py b/new.py\n"
        "similarity index 90%\n"
        "rename from old.py\n"
        "rename to new.py\n"
        "@@ -1,2 +1,2 @@\n"
        "-x = 1\n"
        "+x = 2\n"
        " y = 3\n"
        "diff --git a/logo.png b/logo.png\n"
        "Binary files a/logo.png and b/logo.png differ\n"
    )
    renamed, binary = parse_diff(diff).files
    assert (renamed.status, renamed.path, renamed.previous_path) == (
        "renamed",
        "new.py",
        "old.py",
    )
    assert binary.status == "binary"
    assert binary.hunks == []


def test_hunk_header_without_counts_defaults_to_one_line() -> None:
    diff = "diff --git a/a.txt b/a.txt\n@@ -1 +1 @@\n-old\n+new\n"
    hunk = parse_diff(diff).files[0].hunks[0]
    assert (hunk.old_lines, hunk.new_lines) == (1, 1)
    assert hunk.added_lines == [1]


def test_no_newline_marker_does_not_shift_line_numbers() -> None:
    diff = (
        "diff --git a/a.txt b/a.txt\n"
        "@@ -1,2 +1,2 @@\n"
        " first\n"
        "-second\n"
        "\\ No newline at end of file\n"
        "+second!\n"
    )
    assert parse_diff(diff).files[0].commentable_lines == [2]


def test_truncation_drops_whole_files_and_flags_the_summary() -> None:
    summary = parse_diff(SAMPLE_DIFF, max_bytes=200)
    assert summary.truncated is True
    assert [f.path for f in summary.files] == ["src/app.py"]


def test_empty_diff_is_not_an_error() -> None:
    summary = parse_diff("")
    assert summary.files == []
    assert summary.total_additions == 0
