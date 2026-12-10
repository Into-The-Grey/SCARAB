"""Native Qt source editor and theme-aware Arduino/C++ syntax highlighting."""

from __future__ import annotations

import re

from PySide6.QtCore import QRect, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFont,
    QPainter,
    QPaintEvent,
    QSyntaxHighlighter,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextFormat,
    QTextOption,
)
from PySide6.QtWidgets import QPlainTextEdit, QTextEdit, QWidget

from scarab.ui.themes.tokens import ThemeName, theme_tokens
from scarab.ui.themes.typography import code_font

SYNTAX_TOKEN_ROLES = {
    "keyword": "interactive",
    "type": "support-information",
    "function": "link-primary",
    "string": "support-success",
    "number": "support-information",
    "comment": "text-secondary",
    "preprocessor": "link-hover",
    "operator": "text-primary",
    "punctuation": "text-primary",
    "constant": "support-information",
}

_RULES: tuple[tuple[str, str], ...] = (
    (
        r"\b(?:if|else|for|while|do|switch|case|break|continue|return|class|struct|"
        r"enum|public|private|protected|const|static|volatile|sizeof|namespace|using|"
        r"template|typename|auto|new|delete|this|try|catch|throw|true|false|nullptr)\b",
        "keyword",
    ),
    (
        r"\b(?:void|bool|char|short|int|long|float|double|unsigned|signed|"
        r"String|byte|word|boolean|size_t|uint\d+_t|int\d+_t)\b",
        "type",
    ),
    (r"\b[A-Za-z_]\w*(?=\s*\()", "function"),
    (
        r"\b(?:HIGH|LOW|INPUT|OUTPUT|INPUT_PULLUP|LED_BUILTIN|A\d+|"
        r"SERIAL_[A-Z]+)\b",
        "constant",
    ),
    (r"\b\d+(?:\.\d+)?(?:[uUlLfF]+)?\b", "number"),
    (r"#[ \t]*[A-Za-z_]\w*.*$", "preprocessor"),
    (r"[+\-*/%=!<>&|^~?:]+", "operator"),
    (r"[{}()\[\];,.]", "punctuation"),
)


class CppSyntaxHighlighter(QSyntaxHighlighter):
    """Highlight common C/C++ and Arduino syntax without execution-oriented completion."""

    def __init__(self, document: QTextDocument, theme: ThemeName) -> None:
        super().__init__(document)
        self._theme = theme
        self._rules: list[tuple[re.Pattern[str], QTextCharFormat]] = []
        self._formats: dict[str, QTextCharFormat] = {}
        self._comment_format = QTextCharFormat()
        self.set_theme(theme)

    def set_theme(self, theme: ThemeName) -> None:
        tokens = theme_tokens(theme)
        self._theme = theme
        self._formats = {}
        for token_name, role in SYNTAX_TOKEN_ROLES.items():
            char_format = QTextCharFormat()
            char_format.setForeground(QColor(tokens[role]))
            if token_name == "preprocessor":
                char_format.setFontWeight(QFont.Weight.DemiBold)
            self._formats[token_name] = char_format
        self._rules = []
        for pattern, token_name in _RULES:
            self._rules.append((re.compile(pattern), self._formats[token_name]))
        self._comment_format = QTextCharFormat()
        self._comment_format.setForeground(QColor(tokens[SYNTAX_TOKEN_ROLES["comment"]]))
        self.rehighlight()

    def highlightBlock(self, text: str) -> None:
        self.setCurrentBlockState(0)
        for pattern, char_format in self._rules:
            for match in pattern.finditer(text):
                self.setFormat(match.start(), match.end() - match.start(), char_format)

        for match in re.finditer(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'', text):
            self.setFormat(
                match.start(),
                match.end() - match.start(),
                self._formats["string"],
            )

        self._highlight_comments(text)

    def _highlight_comments(self, text: str) -> None:
        comment_start = 0 if self.previousBlockState() == 1 else text.find("/*")
        while comment_start >= 0:
            comment_end = text.find("*/", comment_start + 2)
            if comment_end < 0:
                self.setFormat(comment_start, len(text) - comment_start, self._comment_format)
                self.setCurrentBlockState(1)
                return
            self.setFormat(
                comment_start,
                comment_end + 2 - comment_start,
                self._comment_format,
            )
            comment_start = text.find("/*", comment_end + 2)

        line_comment = text.find("//")
        if line_comment >= 0:
            self.setFormat(line_comment, len(text) - line_comment, self._comment_format)


class LineNumberArea(QWidget):
    def __init__(self, editor: SourceEditor) -> None:
        super().__init__(editor)
        self.editor = editor

    def sizeHint(self) -> QSize:
        return QSize(self.editor.line_number_width(), 0)

    def paintEvent(self, event: QPaintEvent) -> None:
        self.editor.paint_line_numbers(event)


class SourceEditor(QPlainTextEdit):
    """QPlainTextEdit with line numbers, local editing preferences, and C++ highlighting."""

    cursor_position_changed = Signal(int, int)

    def __init__(
        self,
        *,
        theme: ThemeName = ThemeName.GRAY100,
        font_size: int = 14,
        indentation_width: int = 4,
        use_tabs: bool = False,
        auto_indent: bool = True,
        line_wrapping: bool = False,
        show_line_numbers: bool = True,
        highlight_current_line: bool = True,
        show_whitespace: bool = False,
        read_only: bool = False,
    ) -> None:
        super().__init__()
        self._theme = theme
        self.indentation_width = min(8, max(1, indentation_width))
        self.use_tabs = use_tabs
        self.auto_indent = auto_indent
        self.show_line_numbers = show_line_numbers
        self.highlight_current_line = highlight_current_line
        self._line_number_area = LineNumberArea(self)
        self.highlighter = CppSyntaxHighlighter(self.document(), theme)
        self.setFont(code_font(font_size))
        self.setReadOnly(read_only)
        self.setLineWrapMode(
            QPlainTextEdit.LineWrapMode.WidgetWidth
            if line_wrapping
            else QPlainTextEdit.LineWrapMode.NoWrap
        )
        self.setAccessibleName("Arduino C++ source editor")
        self.setAccessibleDescription(
            "Plain-text editor for ordinary Arduino source. Restricted research is not opened here."
        )
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * self.indentation_width)
        self._set_whitespace_visible(show_whitespace)
        self.blockCountChanged.connect(self._update_line_number_width)
        self.updateRequest.connect(self._update_line_number_area)
        self.cursorPositionChanged.connect(self._update_cursor_state)
        self.textChanged.connect(self._update_cursor_state)
        self._update_line_number_width()
        self._update_current_line()

    @property
    def line_number_area(self) -> LineNumberArea:
        return self._line_number_area

    @property
    def theme(self) -> ThemeName:
        return self._theme

    def set_theme(self, theme: ThemeName) -> None:
        self._theme = theme
        self.highlighter.set_theme(theme)
        self._update_current_line()
        self.viewport().update()

    def set_editor_preferences(
        self,
        *,
        font_size: int,
        indentation_width: int,
        use_tabs: bool,
        auto_indent: bool,
        line_wrapping: bool,
        show_line_numbers: bool,
        highlight_current_line: bool,
        show_whitespace: bool,
    ) -> None:
        self.setFont(code_font(font_size))
        self.indentation_width = min(8, max(1, indentation_width))
        self.setTabStopDistance(self.fontMetrics().horizontalAdvance(" ") * self.indentation_width)
        self.use_tabs = use_tabs
        self.auto_indent = auto_indent
        self.setLineWrapMode(
            QPlainTextEdit.LineWrapMode.WidgetWidth
            if line_wrapping
            else QPlainTextEdit.LineWrapMode.NoWrap
        )
        self.show_line_numbers = show_line_numbers
        self.highlight_current_line = highlight_current_line
        self._set_whitespace_visible(show_whitespace)
        self._update_line_number_width()
        self._update_current_line()

    def line_number_width(self) -> int:
        if not self.show_line_numbers:
            return 0
        digits = max(2, len(str(max(1, self.blockCount()))))
        return 12 + self.fontMetrics().horizontalAdvance("9") * digits

    def paint_line_numbers(self, event: QPaintEvent) -> None:
        rect = event.rect()
        tokens = theme_tokens(self._theme)
        painter = QPainter(self._line_number_area)
        painter.fillRect(rect, QColor(tokens["layer-01"]))
        block = self.firstVisibleBlock()
        block_number = block.blockNumber()
        top = round(self.blockBoundingGeometry(block).translated(self.contentOffset()).top())
        bottom = top + round(self.blockBoundingRect(block).height())
        painter.setPen(QColor(tokens["text-secondary"]))
        while block.isValid() and top <= rect.bottom():
            if block.isVisible() and bottom >= rect.top():
                painter.drawText(
                    0,
                    top,
                    self._line_number_area.width() - 6,
                    self.fontMetrics().height(),
                    Qt.AlignmentFlag.AlignRight,
                    str(block_number + 1),
                )
            block = block.next()
            top = bottom
            bottom = top + round(self.blockBoundingRect(block).height())
            block_number += 1

    def find_next(self, search: str, *, case_sensitive: bool = False) -> bool:
        if not search:
            return False
        flags = QTextDocument.FindFlag(0)
        if case_sensitive:
            flags |= QTextDocument.FindFlag.FindCaseSensitively
        cursor = self.document().find(search, self.textCursor(), flags)
        if cursor.isNull():
            cursor = self.document().find(search, 0, flags)
        if cursor.isNull():
            return False
        self.setTextCursor(cursor)
        return True

    def replace_current(self, search: str, replacement: str) -> bool:
        cursor = self.textCursor()
        if not cursor.hasSelection() or cursor.selectedText() != search:
            if not self.find_next(search):
                return False
            cursor = self.textCursor()
        cursor.insertText(replacement)
        self.setTextCursor(cursor)
        return True

    def replace_all(self, search: str, replacement: str) -> int:
        if not search:
            return 0
        document_cursor = QTextCursor(self.document())
        document_cursor.beginEditBlock()
        cursor = QTextCursor(self.document())
        cursor.movePosition(QTextCursor.MoveOperation.Start)
        count = 0
        while True:
            found = self.document().find(search, cursor)
            if found.isNull():
                break
            found.insertText(replacement)
            cursor = found
            count += 1
        document_cursor.endEditBlock()
        return count

    def go_to_line(self, line_number: int) -> bool:
        if line_number < 1:
            return False
        block = self.document().findBlockByNumber(line_number - 1)
        if not block.isValid():
            return False
        cursor = QTextCursor(block)
        self.setTextCursor(cursor)
        self.centerCursor()
        return True

    def cursor_position(self) -> tuple[int, int]:
        cursor = self.textCursor()
        return cursor.blockNumber() + 1, cursor.positionInBlock() + 1

    def set_document_text(self, text: str) -> None:
        self.setPlainText(text)
        self.document().setModified(False)

    def _update_line_number_width(self, *_: object) -> None:
        self.setViewportMargins(self.line_number_width(), 0, 0, 0)
        self._line_number_area.update()

    def _update_line_number_area(self, rect: QRect, dy: int) -> None:
        if dy:
            self._line_number_area.scroll(0, dy)
        else:
            self._line_number_area.update(
                0, rect.y(), self._line_number_area.width(), rect.height()
            )
        if rect.contains(self.viewport().rect()):
            self._update_line_number_width()

    def _update_current_line(self) -> None:
        tokens = theme_tokens(self._theme)
        selections: list[QTextEdit.ExtraSelection] = []
        if not self.isReadOnly() and self.highlight_current_line:
            selection = QTextEdit.ExtraSelection()
            selection.format.setBackground(QColor(tokens["background-selected"]))
            selection.format.setProperty(QTextFormat.Property.FullWidthSelection, True)
            selection.cursor = self.textCursor()
            selection.cursor.clearSelection()
            selections.append(selection)
        match = self._matching_bracket()
        if match is not None:
            for position in match:
                selection = QTextEdit.ExtraSelection()
                selection.cursor = QTextCursor(self.document())
                selection.cursor.setPosition(position)
                selection.cursor.movePosition(
                    QTextCursor.MoveOperation.NextCharacter,
                    QTextCursor.MoveMode.KeepAnchor,
                )
                selection.format.setBackground(QColor(tokens["layer-selected"]))
                selection.format.setForeground(QColor(tokens["text-primary"]))
                selections.append(selection)
        self.setExtraSelections(selections)

    def _matching_bracket(self) -> tuple[int, int] | None:
        source = self.toPlainText()
        cursor_position = self.textCursor().position()
        pairs = {"(": ")", "[": "]", "{": "}"}
        reverse = {closing: opening for opening, closing in pairs.items()}
        selected = next(
            (
                position
                for position in (cursor_position, cursor_position - 1)
                if 0 <= position < len(source)
                and (source[position] in pairs or source[position] in reverse)
            ),
            None,
        )
        if selected is None:
            return None
        bracket = source[selected]
        opening = bracket in pairs
        target = pairs[bracket] if opening else reverse[bracket]
        direction = 1 if opening else -1
        depth = 1
        ignored = self._non_code_positions(source)
        position = selected + direction
        while 0 <= position < len(source):
            character = source[position]
            if position not in ignored:
                if character == bracket:
                    depth += 1
                elif character == target:
                    depth -= 1
                    if depth == 0:
                        return selected, position
            position += direction
        return None

    @staticmethod
    def _non_code_positions(source: str) -> set[int]:
        ignored: set[int] = set()
        state = "code"
        quote = ""
        index = 0
        while index < len(source):
            char = source[index]
            following = source[index + 1] if index + 1 < len(source) else ""
            if state == "code":
                if char == "/" and following == "/":
                    state = "line-comment"
                    ignored.update((index, index + 1))
                    index += 2
                    continue
                if char == "/" and following == "*":
                    state = "block-comment"
                    ignored.update((index, index + 1))
                    index += 2
                    continue
                if char in {'"', "'"}:
                    state = "string"
                    quote = char
                    ignored.add(index)
            elif state == "line-comment":
                if char == "\n":
                    state = "code"
                else:
                    ignored.add(index)
            elif state == "block-comment":
                ignored.add(index)
                if char == "*" and following == "/":
                    ignored.add(index + 1)
                    index += 2
                    state = "code"
                    continue
            elif state == "string":
                ignored.add(index)
                if char == "\\" and following:
                    ignored.add(index + 1)
                    index += 2
                    continue
                if char == quote:
                    state = "code"
            index += 1
        return ignored

    def _update_cursor_state(self, *_: object) -> None:
        self._update_current_line()
        line, column = self.cursor_position()
        self.cursor_position_changed.emit(line, column)

    def _set_whitespace_visible(self, visible: bool) -> None:
        option = self.document().defaultTextOption()
        flags = option.flags()
        if visible:
            flags |= QTextOption.Flag.ShowTabsAndSpaces
        else:
            flags &= ~QTextOption.Flag.ShowTabsAndSpaces
        option.setFlags(flags)
        self.document().setDefaultTextOption(option)

    def _indent_unit(self) -> str:
        return "\t" if self.use_tabs else " " * self.indentation_width

    def keyPressEvent(self, event) -> None:
        if self.isReadOnly():
            super().keyPressEvent(event)
            return
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and self.auto_indent:
            self._insert_indented_newline()
            event.accept()
            return
        if (
            event.key() == Qt.Key.Key_Tab
            and not event.modifiers() & Qt.KeyboardModifier.ShiftModifier
        ):
            self.textCursor().insertText(self._indent_unit())
            event.accept()
            return
        if event.key() == Qt.Key.Key_Tab and event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
            self._dedent_current_line()
            event.accept()
            return
        super().keyPressEvent(event)

    def _insert_indented_newline(self) -> None:
        cursor = self.textCursor()
        line = cursor.block().text()
        position = cursor.positionInBlock()
        before_cursor = line[:position]
        indentation = re.match(r"[ \t]*", line)
        prefix = indentation.group(0) if indentation else ""
        increase = before_cursor.rstrip().endswith(("{", "[", "("))
        decrease = before_cursor.strip().startswith(("}", "]", ")"))
        if decrease and len(prefix) >= len(self._indent_unit()):
            prefix = prefix[: -len(self._indent_unit())]
        cursor.beginEditBlock()
        cursor.insertText("\n" + prefix + (self._indent_unit() if increase else ""))
        cursor.endEditBlock()
        self.setTextCursor(cursor)

    def _dedent_current_line(self) -> None:
        cursor = self.textCursor()
        cursor.beginEditBlock()
        cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
        for _ in range(self.indentation_width):
            if cursor.block().text().startswith("\t"):
                cursor.movePosition(
                    QTextCursor.MoveOperation.NextCharacter,
                    QTextCursor.MoveMode.KeepAnchor,
                )
                if cursor.selectedText() == "\t":
                    cursor.removeSelectedText()
                break
            cursor.movePosition(
                QTextCursor.MoveOperation.NextCharacter,
                QTextCursor.MoveMode.KeepAnchor,
            )
            if cursor.selectedText() != " ":
                cursor.clearSelection()
                break
            cursor.removeSelectedText()
            cursor.movePosition(QTextCursor.MoveOperation.StartOfBlock)
        cursor.endEditBlock()
        self.setTextCursor(cursor)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        rect = self.contentsRect()
        self._line_number_area.setGeometry(
            QRect(rect.left(), rect.top(), self.line_number_width(), rect.height())
        )
