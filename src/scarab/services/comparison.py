"""Deterministic, read-only comparison primitives for historical snapshots."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class DifferenceKind(StrEnum):
    UNCHANGED = "unchanged"
    ADDED = "added"
    REMOVED = "removed"
    MODIFIED = "modified"
    COLLAPSED = "collapsed"


@dataclass(frozen=True, slots=True)
class ComparisonOptions:
    context_lines: int = 3
    ignore_whitespace: bool = False
    ignore_case: bool = False
    highlight_characters: bool = True

    def __post_init__(self) -> None:
        if not 0 <= self.context_lines <= 100:
            raise ValueError("Context lines must be between 0 and 100.")


@dataclass(frozen=True, slots=True)
class DiffRow:
    kind: DifferenceKind
    old_line_number: int | None
    new_line_number: int | None
    old_text: str | None
    new_text: str | None
    old_changed_spans: tuple[tuple[int, int], ...] = ()
    new_changed_spans: tuple[tuple[int, int], ...] = ()
    collapsed_count: int = 0


@dataclass(frozen=True, slots=True)
class ComparisonStats:
    old_lines: int
    new_lines: int
    added_lines: int
    removed_lines: int
    modified_lines: int
    unchanged_lines: int
    empty_line_changes: int
    whitespace_only_changes: int
    old_characters: int
    new_characters: int
    character_difference: int
    old_utf8_bytes: int
    new_utf8_bytes: int
    byte_difference: int
    eof_newline_changed: bool
    line_ending_changed: bool


@dataclass(frozen=True, slots=True)
class TextComparison:
    rows: tuple[DiffRow, ...]
    stats: ComparisonStats
    inline_text: str


ChangeSpans = tuple[tuple[int, int], ...]


@dataclass(frozen=True, slots=True)
class MetadataChange:
    field: str
    before: Any
    after: Any
    change_type: str


def _line_body(line: str) -> str:
    return line.rstrip("\r\n")


def _comparison_key(line: str, options: ComparisonOptions) -> str:
    value = _line_body(line)
    if options.ignore_whitespace:
        value = "".join(value.split())
    if options.ignore_case:
        value = value.casefold()
    return value


def _changed_spans(before: str, after: str) -> tuple[ChangeSpans, ChangeSpans]:
    before_spans: list[tuple[int, int]] = []
    after_spans: list[tuple[int, int]] = []
    matcher = difflib.SequenceMatcher(a=before, b=after, autojunk=False)
    for tag, a_start, a_end, b_start, b_end in matcher.get_opcodes():
        if tag != "equal":
            if a_start != a_end:
                before_spans.append((a_start, a_end))
            if b_start != b_end:
                after_spans.append((b_start, b_end))
    return tuple(before_spans), tuple(after_spans)


def _line_endings(text: str) -> set[str]:
    return set(re.findall(r"\r\n|\r|\n", text))


def _has_eof_newline(text: str) -> bool:
    return text.endswith(("\n", "\r"))


def compare_text(
    before: str,
    after: str,
    options: ComparisonOptions = ComparisonOptions(),
) -> TextComparison:
    """Compare two snapshots without modifying either input."""
    old_lines = before.splitlines(keepends=True)
    new_lines = after.splitlines(keepends=True)
    old_keys = [_comparison_key(line, options) for line in old_lines]
    new_keys = [_comparison_key(line, options) for line in new_lines]
    matcher = difflib.SequenceMatcher(a=old_keys, b=new_keys, autojunk=False)
    rows: list[DiffRow] = []
    old_cursor = new_cursor = 1
    for tag, old_start, old_end, new_start, new_end in matcher.get_opcodes():
        old_count = old_end - old_start
        if tag == "equal":
            for offset in range(old_count):
                rows.append(
                    DiffRow(
                        DifferenceKind.UNCHANGED,
                        old_cursor,
                        new_cursor,
                        _line_body(old_lines[old_start + offset]),
                        _line_body(new_lines[new_start + offset]),
                    )
                )
                old_cursor += 1
                new_cursor += 1
            continue
        if tag == "delete":
            for line in old_lines[old_start:old_end]:
                rows.append(
                    DiffRow(
                        DifferenceKind.REMOVED,
                        old_cursor,
                        None,
                        _line_body(line),
                        None,
                    )
                )
                old_cursor += 1
            continue
        if tag == "insert":
            for line in new_lines[new_start:new_end]:
                rows.append(
                    DiffRow(
                        DifferenceKind.ADDED,
                        None,
                        new_cursor,
                        None,
                        _line_body(line),
                    )
                )
                new_cursor += 1
            continue

        old_chunk = old_lines[old_start:old_end]
        new_chunk = new_lines[new_start:new_end]
        paired = min(len(old_chunk), len(new_chunk))
        for old_line, new_line in zip(old_chunk[:paired], new_chunk[:paired], strict=True):
            old_text = _line_body(old_line)
            new_text = _line_body(new_line)
            old_spans, new_spans = (
                _changed_spans(old_text, new_text) if options.highlight_characters else ((), ())
            )
            rows.append(
                DiffRow(
                    DifferenceKind.MODIFIED,
                    old_cursor,
                    new_cursor,
                    old_text,
                    new_text,
                    old_spans,
                    new_spans,
                )
            )
            old_cursor += 1
            new_cursor += 1
        for line in old_chunk[paired:]:
            rows.append(DiffRow(DifferenceKind.REMOVED, old_cursor, None, _line_body(line), None))
            old_cursor += 1
        for line in new_chunk[paired:]:
            rows.append(DiffRow(DifferenceKind.ADDED, None, new_cursor, None, _line_body(line)))
            new_cursor += 1

    added = sum(row.kind is DifferenceKind.ADDED for row in rows)
    removed = sum(row.kind is DifferenceKind.REMOVED for row in rows)
    modified = sum(row.kind is DifferenceKind.MODIFIED for row in rows)
    unchanged = sum(row.kind is DifferenceKind.UNCHANGED for row in rows)
    empty_changes = sum(
        row.kind is not DifferenceKind.UNCHANGED and (row.old_text == "" or row.new_text == "")
        for row in rows
    )
    whitespace_changes = sum(
        row.kind is DifferenceKind.MODIFIED
        and row.old_text is not None
        and row.new_text is not None
        and "".join(row.old_text.split()) == "".join(row.new_text.split())
        for row in rows
    )
    old_endings = _line_endings(before)
    new_endings = _line_endings(after)
    # Compare line-aligned terminators too, so mixed endings with equal sets are detected.
    aligned_endings_changed = any(
        old_end and new_end and old_end != new_end
        for row in rows
        if row.old_line_number is not None and row.new_line_number is not None
        for old_line in (old_lines[row.old_line_number - 1],)
        for new_line in (new_lines[row.new_line_number - 1],)
        for old_end, new_end in (
            (old_line[len(_line_body(old_line)) :], new_line[len(_line_body(new_line)) :]),
        )
    )
    stats = ComparisonStats(
        old_lines=len(old_lines),
        new_lines=len(new_lines),
        added_lines=added,
        removed_lines=removed,
        modified_lines=modified,
        unchanged_lines=unchanged,
        empty_line_changes=empty_changes,
        whitespace_only_changes=whitespace_changes,
        old_characters=len(before),
        new_characters=len(after),
        character_difference=len(after) - len(before),
        old_utf8_bytes=len(before.encode("utf-8")),
        new_utf8_bytes=len(after.encode("utf-8")),
        byte_difference=len(after.encode("utf-8")) - len(before.encode("utf-8")),
        eof_newline_changed=_has_eof_newline(before) != _has_eof_newline(after),
        line_ending_changed=bool(
            aligned_endings_changed or (old_endings and new_endings and old_endings != new_endings)
        ),
    )
    inline = "".join(
        f"  {row.old_text or ''}\n"
        if row.kind is DifferenceKind.UNCHANGED
        else f"- {row.old_text or ''}\n+ {row.new_text or ''}\n"
        if row.kind is DifferenceKind.MODIFIED
        else f"- {row.old_text or ''}\n"
        if row.kind is DifferenceKind.REMOVED
        else f"+ {row.new_text or ''}\n"
        for row in rows
        if row.kind is not DifferenceKind.COLLAPSED
    )
    return TextComparison(tuple(rows), stats, inline)


def collapse_unchanged(rows: tuple[DiffRow, ...], context_lines: int) -> tuple[DiffRow, ...]:
    """Collapse long unchanged runs while retaining configured edge context."""
    if context_lines < 0:
        raise ValueError("Context lines cannot be negative.")
    changed_indices = [
        index for index, row in enumerate(rows) if row.kind is not DifferenceKind.UNCHANGED
    ]
    if not changed_indices:
        return (
            (DiffRow(DifferenceKind.COLLAPSED, None, None, None, None, collapsed_count=len(rows)),)
            if rows
            else ()
        )
    keep: set[int] = set()
    for index in changed_indices:
        keep.update(range(max(0, index - context_lines), min(len(rows), index + context_lines + 1)))
    output: list[DiffRow] = []
    index = 0
    while index < len(rows):
        if index in keep:
            output.append(rows[index])
            index += 1
            continue
        end = index
        while end < len(rows) and end not in keep:
            end += 1
        output.append(
            DiffRow(
                DifferenceKind.COLLAPSED,
                None,
                None,
                None,
                None,
                collapsed_count=end - index,
            )
        )
        index = end
    return tuple(output)


def compare_metadata(before: dict[str, Any], after: dict[str, Any]) -> tuple[MetadataChange, ...]:
    """Compare metadata fields deterministically; list order does not affect set-like values."""
    output: list[MetadataChange] = []
    for field in sorted(before.keys() | after.keys()):
        old_value = before.get(field)
        new_value = after.get(field)
        old_comparable = sorted(old_value) if isinstance(old_value, list) else old_value
        new_comparable = sorted(new_value) if isinstance(new_value, list) else new_value
        if field not in before:
            change_type = "added"
        elif field not in after:
            change_type = "removed"
        elif old_comparable != new_comparable:
            change_type = "modified"
        else:
            change_type = "unchanged"
        output.append(MetadataChange(field, old_value, new_value, change_type))
    return tuple(output)
