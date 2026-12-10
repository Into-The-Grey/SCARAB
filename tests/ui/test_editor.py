from PySide6.QtCore import Qt

from scarab.ui.editor import SourceEditor
from scarab.ui.themes.tokens import ThemeName, theme_tokens


def test_cpp_syntax_highlighting_tracks_each_application_theme(qtbot):
    editor = SourceEditor()
    qtbot.addWidget(editor)
    editor.set_document_text('void setup() { Serial.println("ready"); }')
    expected_themes = (
        ThemeName.WHITE,
        ThemeName.GRAY10,
        ThemeName.GRAY90,
        ThemeName.GRAY100,
    )

    for theme in expected_themes:
        editor.set_theme(theme)
        ranges = editor.document().firstBlock().layout().formats()
        foregrounds = {item.format.foreground().color().name() for item in ranges}
        assert theme_tokens(theme)["support-success"] in foregrounds
        assert theme_tokens(theme)["support-information"] in foregrounds


def test_editor_indentation_search_replace_and_line_navigation(qtbot):
    editor = SourceEditor(indentation_width=2)
    qtbot.addWidget(editor)
    editor.show()
    editor.set_document_text("void setup() {")
    cursor = editor.textCursor()
    cursor.movePosition(cursor.MoveOperation.End)
    editor.setTextCursor(cursor)

    qtbot.keyClick(editor, Qt.Key.Key_Return)
    assert editor.toPlainText() == "void setup() {\n  "
    qtbot.keyClick(editor, Qt.Key.Key_Tab)
    assert editor.toPlainText() == "void setup() {\n    "

    editor.set_document_text("foo foo\nbar")
    assert editor.find_next("bar")
    assert editor.cursor_position() == (2, 4)
    assert editor.replace_current("bar", "baz")
    assert editor.replace_all("foo", "longfoo") == 2
    assert editor.toPlainText() == "longfoo longfoo\nbaz"
    assert editor.go_to_line(2)
    assert editor.cursor_position() == (2, 1)
    assert not editor.go_to_line(3)


def test_editor_line_numbers_expand_and_can_be_hidden(qtbot):
    editor = SourceEditor()
    qtbot.addWidget(editor)

    editor.set_document_text("\n".join("line" for _ in range(120)))
    assert editor.line_number_width() > 0
    editor.set_editor_preferences(
        font_size=14,
        indentation_width=4,
        use_tabs=False,
        auto_indent=True,
        line_wrapping=False,
        show_line_numbers=False,
        highlight_current_line=True,
        show_whitespace=False,
    )
    assert editor.line_number_width() == 0


def test_matching_brackets_ignores_quoted_and_commented_braces(qtbot):
    editor = SourceEditor()
    qtbot.addWidget(editor)
    source = 'void setup() { const char* value = "}"; /* { */ }\n'
    editor.set_document_text(source)
    cursor = editor.textCursor()
    cursor.setPosition(source.index("{"))
    editor.setTextCursor(cursor)

    selections = editor.extraSelections()
    assert len(selections) == 3
    bracket_positions = {selection.cursor.selectionStart() for selection in selections[1:]}
    assert bracket_positions == {source.index("{"), source.rindex("}")}
