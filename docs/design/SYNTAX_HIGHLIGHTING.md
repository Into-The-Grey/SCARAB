# Syntax highlighting

`CppSyntaxHighlighter` applies language-neutral semantic token names to common Arduino and
C/C++ source constructs. The highlighter is independent of the UI theme implementation and
resolves each role through `theme_tokens()`.

| Syntax token | Semantic color role |
| --- | --- |
| Keyword | `interactive` |
| Type | `support-information` |
| Function | `link-primary` |
| String | `support-success` |
| Numeric literal | `support-information` |
| Comment | `text-secondary` |
| Preprocessor directive | `link-hover` |
| Operator | `text-primary` |
| Punctuation | `text-primary` |
| Constant | `support-information` |

String and comment ranges are applied after general rules so text inside those ranges is
displayed as a literal or comment. Block-comment state is carried across document blocks.
These are syntax-only cues; no code analysis, completion, execution, or payload suggestion
is provided.

The four theme token maps provide the color values. Automated tests verify that highlighting
is refreshed when themes change. Manual visual and accessibility checks are still required.
