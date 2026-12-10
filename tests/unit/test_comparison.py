import pytest

from scarab.services.comparison import (
    ComparisonOptions,
    DifferenceKind,
    collapse_unchanged,
    compare_metadata,
    compare_text,
)


def test_comparison_counts_changes_and_highlights_modified_characters():
    result = compare_text("same\nold value\n", "same\nnew value\nadded\n")

    assert [row.kind for row in result.rows] == [
        DifferenceKind.UNCHANGED,
        DifferenceKind.MODIFIED,
        DifferenceKind.ADDED,
    ]
    assert result.rows[1].old_changed_spans
    assert result.rows[1].new_changed_spans
    assert result.stats.added_lines == 1
    assert result.stats.modified_lines == 1
    assert result.stats.unchanged_lines == 1
    assert result.stats.eof_newline_changed is False


def test_comparison_reports_blank_whitespace_and_eof_differences():
    result = compare_text("  value\n\n", "value\n ")

    assert result.stats.whitespace_only_changes == 2
    assert result.stats.empty_line_changes == 1
    assert result.stats.eof_newline_changed is True
    assert result.stats.old_utf8_bytes != result.stats.new_utf8_bytes


def test_comparison_options_only_change_presentation():
    result = compare_text(
        "Hello World\n",
        "hello   world\n",
        ComparisonOptions(ignore_whitespace=True, ignore_case=True),
    )

    assert result.rows[0].kind is DifferenceKind.UNCHANGED
    assert result.stats.old_characters != result.stats.new_characters


def test_comparison_handles_unicode_empty_and_line_ending_variants():
    assert compare_text("", "").rows == ()
    unicode_result = compare_text("café\r\n", "café\n")
    assert unicode_result.stats.line_ending_changed is True
    assert unicode_result.stats.old_utf8_bytes == len("café\r\n".encode())
    assert compare_text("α\n", "β\n").rows[0].kind is DifferenceKind.MODIFIED


def test_comparison_reports_mixed_terminators_separately_from_final_newline():
    mixed = compare_text("one\ntwo\r\nthree\n", "one\ntwo\nthree\r\n").stats
    assert mixed.line_ending_changed
    assert not mixed.eof_newline_changed
    assert mixed.unchanged_lines == 3
    eof_only = compare_text("one", "one\n").stats
    assert eof_only.eof_newline_changed
    assert not eof_only.line_ending_changed
    assert eof_only.character_difference == eof_only.byte_difference == 1


def test_comparison_is_deterministic_and_directional():
    first = compare_text("a\nb\n", "a\nc\n")
    second = compare_text("a\nb\n", "a\nc\n")
    reversed_result = compare_text("a\nc\n", "a\nb\n")

    assert first == second
    assert first.inline_text != reversed_result.inline_text
    assert first.stats.added_lines == reversed_result.stats.removed_lines


def test_metadata_comparison_treats_reordered_tags_as_unchanged():
    result = compare_metadata(
        {"name": "A", "tags": ["one", "two"]},
        {"name": "B", "tags": ["two", "one"]},
    )

    assert [(item.field, item.change_type) for item in result] == [
        ("name", "modified"),
        ("tags", "unchanged"),
    ]


def test_collapse_unchanged_keeps_context_and_validates_input():
    rows = compare_text("a\nb\nc\nd\ne\n", "a\nB\nc\nd\ne\n").rows

    collapsed = collapse_unchanged(rows, 1)

    assert any(row.kind is DifferenceKind.COLLAPSED for row in collapsed)
    assert any(row.collapsed_count > 0 for row in collapsed)
    with pytest.raises(ValueError):
        ComparisonOptions(context_lines=101)
