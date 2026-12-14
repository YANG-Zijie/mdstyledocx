from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import yaml

from mdstyledocx.model import (
    Block,
    CitationSpan,
    CommentSpan,
    Document,
    DocumentBlock,
    FigureBlock,
    FigureReferenceSpan,
    HyperlinkSpan,
    ImageSpan,
    InlineContent,
    InlineElement,
    InlineSpan,
    ReferencesBlock,
    ReviewKind,
    ReviewSpan,
    inline_content,
)
from mdstyledocx.references import REFERENCE_ID_RE, ordered_references, parse_references

HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
BULLET_RE = re.compile(r"^(\s*)[-*+]\s+(.*?)\s*$")
ORDERED_RE = re.compile(r"^(\s*)(\d+)\.\s+(.*?)\s*$")
BLANKLINE_MARKER_RE = re.compile(
    r"^<!--\s*blankline(?:\s*:\s*([+-]?\d+))?\s*-->$"
)
BLANKLINE_PREFIX_RE = re.compile(r"^<!--\s*blankline\b")
# AIMD review marks follow CriticMarkup. Match complete pairs only, at the same
# level as emphasis and code so a code span containing sample markup wins.
REVIEW_DELIMITERS = {"++": "++", "--": "--", "~~": "~~", "==": "==", ">>": "<<"}
REVIEW_KINDS: dict[str, ReviewKind] = {"++": "insert", "--": "delete", "==": "highlight"}
REVIEW_PATTERN = "|".join(
    re.escape(start) + rf"(?:(?!\{{{re.escape(start)}).)*?(?<!\\)" + re.escape(end)
    for start, end in REVIEW_DELIMITERS.items()
)
INLINE_TOKEN_RE = re.compile(
    r"(?P<ticks>`+)(?P<code>.+?)(?P=ticks)(?!`)"
    r"|!\[[^\]]*]\([^)]+\)|\[[^\]]+]\([^)]+\)"
    r"|(?<!\\)\{\{(?:ref_fig\|[^{}|]+|cite\|[^{}]*)\}\}"
    rf"|(?P<review>\\?\{{(?:{REVIEW_PATTERN})\}})"
    r"|\*\*[^*]+\*\*|\*[^*]+\*"
)
CODE_SPAN_RE = re.compile(r"(?P<ticks>`+)(?P<code>.+?)(?P=ticks)(?!`)", re.DOTALL)
IMAGE_RE = re.compile(r"^!\[([^\]]*)\]\(([^)]+)\)$")
HYPERLINK_RE = re.compile(r"^\[([^\]]+)]\(([^)]+)\)$")
FIGURE_REFERENCE_RE = re.compile(r"^\{\{ref_fig\|([^{}|]+)\}\}$")
CITATION_RE = re.compile(r"^\{\{cite\|([^{}]*)\}\}$")
FENCE_START_RE = re.compile(r"^\s*(`{3,}|~{3,})([^`~]*)$")
ALIGN_MARKER_RE = re.compile(r"^:::(?:$|[ \t]+align\b)")
PARAGRAPH_ALIGNMENTS = {"left", "center", "right", "justify"}
# Structured figures derive from AIMD; mdstyledocx additionally permits an
# unreferenced figure to omit id without rewriting the Markdown source.
FIGURE_FENCE_RE = re.compile(r"^\s*```fig\s*$")
FENCE_END_RE = re.compile(r"^\s*```\s*$")
PAGEBREAK_MARKERS = {"<!-- pagebreak -->", "<!--pagebreak-->", "\f", "\\f"}
MAX_BLANK_LINES = 20
TABLE_SEPARATOR_RE = re.compile(r"^:?-{3,}:?$")
FIGURE_FIELDS = {"id", "src", "title", "legend"}


def parse_markdown(text: str, base_path: Path | None = None) -> Document:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n").lstrip("\ufeff")
    lines = normalized.split("\n")
    metadata, body_lines = _parse_frontmatter(lines)
    paragraph_per_line = metadata.get("paragraph_per_line", False)
    if not isinstance(paragraph_per_line, bool):
        raise ValueError("paragraph_per_line must be a YAML boolean (true or false)")
    blocks = _parse_blocks(body_lines, base_path, paragraph_per_line=paragraph_per_line)

    has_title = any(block.kind == "heading" and block.level == 1 for block in blocks)
    if metadata.get("title") and not has_title:
        blocks.insert(
            0,
            Block(
                kind="heading",
                level=1,
                spans=parse_inline(str(metadata["title"]), base_path),
            ),
        )

    if (raw_date := metadata.get("date")) not in (None, ""):
        date_block = Block(
            kind="date",
            spans=parse_inline(str(raw_date), base_path),
        )
        title_index = next(
            (
                index
                for index, block in enumerate(blocks)
                if block.kind == "heading" and block.level == 1
            ),
            None,
        )
        blocks.insert(0 if title_index is None else title_index + 1, date_block)

    document = Document(metadata=metadata, blocks=blocks)
    _validate_figure_references(document)
    ordered_references(document)
    return document


def parse_inline(text: str, base_path: Path | None = None) -> list[InlineElement]:
    spans: list[InlineElement] = []
    cursor = 0
    for match in INLINE_TOKEN_RE.finditer(text):
        _append_plain_span(spans, text[cursor : match.start()])
        cursor = match.end()
        token = match.group()
        if match.group("code") is not None:
            spans.append(InlineSpan(text=match.group("code"), code=True))
            continue
        if match.group("review") is not None:
            spans.extend(_parse_review(token, base_path))
            continue
        image_match = IMAGE_RE.match(token)
        hyperlink_match = HYPERLINK_RE.match(token)
        figure_reference_match = FIGURE_REFERENCE_RE.match(token)
        citation_match = CITATION_RE.match(token)
        if image_match:
            spans.append(
                ImageSpan(
                    path=_resolve_asset_path(image_match.group(2), base_path),
                    alt_text=image_match.group(1),
                )
            )
        elif hyperlink_match:
            spans.append(
                HyperlinkSpan(
                    text=hyperlink_match.group(1),
                    target=hyperlink_match.group(2),
                )
            )
        elif figure_reference_match:
            figure_id = figure_reference_match.group(1).strip()
            if not figure_id:
                raise ValueError("ref_fig must contain a non-empty figure id")
            spans.append(FigureReferenceSpan(figure_id=figure_id))
        elif citation_match:
            reference_ids = [part.strip() for part in citation_match.group(1).split(",")]
            if any(not REFERENCE_ID_RE.fullmatch(part) for part in reference_ids):
                raise ValueError("cite must contain comma-separated, non-empty reference ids")
            spans.append(CitationSpan(reference_ids=list(dict.fromkeys(reference_ids))))
        elif token.startswith("**") and token.endswith("**") and len(token) > 4:
            spans.extend(_emphasized_spans(token[2:-2], base_path, bold=True))
        elif token.startswith("*") and token.endswith("*") and len(token) > 2:
            spans.extend(_emphasized_spans(token[1:-1], base_path, italic=True))
        else:
            _append_plain_span(spans, token)
    _append_plain_span(spans, text[cursor:])
    return spans or [InlineSpan(text="")]


def _parse_review(token: str, base_path: Path | None) -> list[InlineElement]:
    if token.startswith("\\"):
        return [InlineSpan(token[1:])]

    opener, value = token[1:3], token[3:-3]
    if not value.strip():
        return [InlineSpan(token)]
    if opener == ">>":
        return [CommentSpan(value)]

    def reviewed(kind: ReviewKind, content: str) -> ReviewSpan:
        children: list[InlineContent] = []
        for child in parse_inline(content, base_path):
            if isinstance(child, (CommentSpan, ReviewSpan, ImageSpan)):
                raise TypeError("Review marks cannot contain images or nested review marks")
            children.append(child)
        return ReviewSpan(kind, children)

    if opener == "~~":
        pair = re.split(r"(?<!\\)~>", value, maxsplit=1)
        if len(pair) != 2 or not all(side.strip() for side in pair):
            return [InlineSpan(token)]
        return [reviewed("delete", pair[0]), reviewed("insert", pair[1])]
    return [reviewed(REVIEW_KINDS[opener], value)]


def _append_plain_span(spans: list[InlineElement], text: str) -> None:
    if re.search(r"(?<!\\)\{\{cite\b", text):
        raise ValueError("Invalid cite syntax; use '{{cite|reference_id}}'")
    if text:
        spans.append(InlineSpan(text=text))


def _emphasized_spans(
    text: str, base_path: Path | None, *, bold: bool = False, italic: bool = False
) -> list[InlineElement]:
    spans = parse_inline(text, base_path)
    for span in inline_content(spans):
        if isinstance(span, (InlineSpan, CitationSpan)):
            span.bold = span.bold or bold
            span.italic = span.italic or italic
    return spans


def _parse_frontmatter(lines: list[str]) -> tuple[dict[str, Any], list[str]]:
    if not lines or lines[0].strip() != "---":
        return {}, lines

    for index in range(1, len(lines)):
        if lines[index].strip() != "---":
            continue

        source = "\n".join(lines[1:index])
        try:
            metadata = yaml.safe_load(source) or {}
        except yaml.YAMLError as error:
            raise ValueError(f"Invalid YAML frontmatter: {error}") from error

        if not isinstance(metadata, dict):
            raise TypeError("YAML frontmatter must contain a mapping at the top level")
        return metadata, lines[index + 1 :]

    raise ValueError("Unterminated YAML frontmatter")


def _parse_blocks(
    lines: list[str], base_path: Path | None, *, paragraph_per_line: bool
) -> list[DocumentBlock]:
    blocks: list[DocumentBlock] = []
    alignment = None
    index = 0

    while index < len(lines):
        raw = lines[index]
        stripped = raw.strip()

        if not stripped:
            index += 1
            continue

        if ALIGN_MARKER_RE.match(stripped):
            if stripped == ":::":
                if alignment is None:
                    raise ValueError("Unexpected ':::' outside an align block")
                alignment = None
            else:
                if alignment is not None:
                    raise ValueError("Nested align blocks are not supported")
                parts = stripped.split()
                if len(parts) != 3 or parts[1] != "align" or parts[2] not in PARAGRAPH_ALIGNMENTS:
                    raise ValueError("Expected '::: align' followed by left, center, right, or justify")
                alignment = parts[2]
            index += 1
            continue

        if alignment is not None and _starts_new_block(lines, index):
            raise ValueError("Align blocks accept only text paragraphs")

        blank_lines = _parse_blankline_marker(stripped)
        if blank_lines is not None:
            blocks.append(Block(kind="blank_line", blank_lines=blank_lines))
            index += 1
            continue

        if stripped in PAGEBREAK_MARKERS:
            blocks.append(Block(kind="page_break"))
            index += 1
            continue

        figure_result = _parse_figure(lines, index, base_path)
        if figure_result is not None:
            figure, index = figure_result
            blocks.append(figure)
            continue

        fenced_result = _parse_fenced_block(lines, index)
        if fenced_result is not None:
            block, index = fenced_result
            blocks.append(block)
            continue

        heading_match = HEADING_RE.match(raw)
        if heading_match:
            blocks.append(
                Block(
                    kind="heading",
                    level=len(heading_match.group(1)),
                    spans=parse_inline(heading_match.group(2), base_path),
                )
            )
            index += 1
            continue

        table_result = _parse_table(lines, index, base_path)
        if table_result is not None:
            table, index = table_result
            blocks.append(table)
            continue

        bullet_match = BULLET_RE.match(raw)
        if bullet_match:
            item_lines, index = _list_item_lines(lines, index, bullet_match.start(2))
            blocks.append(
                Block(
                    kind="list_item",
                    list_kind="bullet",
                    list_level=len(bullet_match.group(1).replace("\t", "    ")) // 2,
                    spans=parse_inline(_join_paragraph_lines(item_lines), base_path),
                )
            )
            continue

        ordered_match = ORDERED_RE.match(raw)
        if ordered_match:
            item_lines, index = _list_item_lines(lines, index, ordered_match.start(3))
            blocks.append(
                Block(
                    kind="list_item",
                    list_kind="ordered",
                    list_level=len(ordered_match.group(1).replace("\t", "    ")) // 2,
                    number=int(ordered_match.group(2)),
                    spans=parse_inline(_join_paragraph_lines(item_lines), base_path),
                )
            )
            continue

        paragraph_lines: list[str] = []
        while index < len(lines) and not _starts_new_block(lines, index):
            if alignment is not None and lines[index].lstrip().startswith(">"):
                raise ValueError("Align blocks accept only text paragraphs")
            paragraph_lines.append(_strip_blockquote(lines[index]))
            index += 1

        for paragraph in _paragraph_texts(paragraph_lines, paragraph_per_line=paragraph_per_line):
            spans = parse_inline(paragraph, base_path)
            if alignment is not None and any(isinstance(span, ImageSpan) for span in spans):
                raise ValueError("Align blocks accept only text paragraphs")
            blocks.append(Block(kind="paragraph", spans=spans, alignment=alignment))

    if alignment is not None:
        raise ValueError("Unterminated align block: close it with ':::' on its own line")
    return blocks


def _list_item_lines(lines: list[str], index: int, content_start: int) -> tuple[list[str], int]:
    item_lines = [lines[index][content_start:]]
    index += 1
    while index < len(lines) and not _starts_new_block(lines, index):
        item_lines.append(lines[index].lstrip())
        index += 1
    return item_lines, index


def _starts_new_block(lines: list[str], index: int) -> bool:
    line = lines[index]
    stripped = line.strip()
    if not stripped:
        return True
    if ALIGN_MARKER_RE.match(stripped):
        return True
    if BLANKLINE_PREFIX_RE.match(stripped):
        return True
    if stripped in PAGEBREAK_MARKERS:
        return True
    if FENCE_START_RE.match(line):
        return True
    if HEADING_RE.match(line):
        return True
    if _is_table_start(lines, index):
        return True
    if BULLET_RE.match(line):
        return True
    return bool(ORDERED_RE.match(line))


def _parse_blankline_marker(marker: str) -> int | None:
    match = BLANKLINE_MARKER_RE.match(marker)
    if match is None:
        if BLANKLINE_PREFIX_RE.match(marker):
            raise ValueError(
                "Invalid blankline marker; use '<!-- blankline -->' or "
                "'<!-- blankline: N -->'"
            )
        return None

    count = int(match.group(1) or 1)
    if count < 1 or count > MAX_BLANK_LINES:
        raise ValueError(
            f"Blankline count must be between 1 and {MAX_BLANK_LINES}"
        )
    return count


def _parse_fenced_block(
    lines: list[str], index: int
) -> tuple[Block | ReferencesBlock, int] | None:
    match = FENCE_START_RE.match(lines[index])
    if match is None:
        return None
    fence, info = match.groups()
    info = info.strip()
    if info.startswith("refs") and info != "refs":
        raise ValueError("refs fence does not support options; use '```refs'")
    closing = re.compile(r"^\s*" + re.escape(fence[0]) + "{" + str(len(fence)) + r",}\s*$")
    end = next((i for i in range(index + 1, len(lines)) if closing.match(lines[i])), None)
    if end is None:
        if info == "refs":
            raise ValueError("Unterminated refs block")
        end = len(lines)
    source = "\n".join(lines[index + 1 : end])
    if info == "refs":
        return ReferencesBlock(parse_references(source)), end + 1
    return Block(kind="code", spans=[InlineSpan(text=source, code=True)]), end + 1


def _parse_figure(
    lines: list[str], index: int, base_path: Path | None
) -> tuple[FigureBlock, int] | None:
    if not FIGURE_FENCE_RE.match(lines[index]):
        return None

    closing_index = next(
        (
            candidate
            for candidate in range(index + 1, len(lines))
            if FENCE_END_RE.match(lines[candidate])
        ),
        None,
    )
    if closing_index is None:
        raise ValueError("Unterminated fig block")

    source = "\n".join(lines[index + 1 : closing_index])
    try:
        data = yaml.safe_load(source) or {}
    except yaml.YAMLError as error:
        raise ValueError(f"Invalid fig YAML: {error}") from error
    if not isinstance(data, dict):
        raise TypeError("fig block must contain a YAML mapping")

    unsupported = sorted(set(data) - FIGURE_FIELDS)
    if unsupported:
        raise ValueError(f"Unsupported fig fields: {', '.join(unsupported)}")

    figure_id = _optional_figure_string(data, "id")
    src = _required_figure_string(data, "src")
    if "://" in src or src.startswith("airalogy.id.file."):
        raise ValueError(
            "mdstyledocx fig src must be a local image path; resolve remote or "
            "Airalogy-managed assets before conversion"
        )
    title = _optional_figure_string(data, "title")
    legend = _optional_figure_string(data, "legend")
    return (
        FigureBlock(
            figure_id=figure_id,
            image=ImageSpan(
                path=_resolve_asset_path(src, base_path),
                alt_text=title or Path(src).stem,
            ),
            title=title,
            legend=legend,
        ),
        closing_index + 1,
    )


def _required_figure_string(data: dict[str, Any], field_name: str) -> str:
    value = _optional_figure_string(data, field_name)
    if value is None:
        raise ValueError(f'fig block must have non-empty "{field_name}" field')
    return value


def _optional_figure_string(data: dict[str, Any], field_name: str) -> str | None:
    value = data.get(field_name)
    if value is None:
        return None
    if not isinstance(value, str):
        raise TypeError(f'fig field "{field_name}" must be a string')
    normalized = value.strip()
    return normalized or None


def _validate_figure_references(document: Document) -> None:
    figure_ids: set[str] = set()
    references: list[str] = []

    for block in document.blocks:
        if isinstance(block, FigureBlock):
            if block.figure_id is None:
                continue
            if block.figure_id in figure_ids:
                raise ValueError(f'Duplicate fig id "{block.figure_id}"')
            figure_ids.add(block.figure_id)
            continue

        if not isinstance(block, Block):
            continue
        references.extend(_figure_reference_ids(block.spans))
        for row in block.table_rows:
            for cell in row:
                references.extend(_figure_reference_ids(cell))

    missing = sorted(set(references) - figure_ids)
    if missing:
        raise ValueError(f"Unknown ref_fig target(s): {', '.join(missing)}")


def _figure_reference_ids(spans: list[InlineElement]) -> list[str]:
    return [
        span.figure_id
        for span in inline_content(spans)
        if isinstance(span, FigureReferenceSpan)
    ]


def _parse_table(
    lines: list[str], index: int, base_path: Path | None
) -> tuple[Block, int] | None:
    if not _is_table_start(lines, index):
        return None

    header_cells = _split_table_row(lines[index])
    separators = _split_table_row(lines[index + 1])
    column_count = len(header_cells)
    if len(separators) != column_count:
        raise ValueError(
            "Markdown table header and separator must have the same column count"
        )

    alignments = [_table_alignment(value) for value in separators]
    rows = [[parse_inline(value, base_path) for value in header_cells]]
    index += 2

    while index < len(lines):
        stripped = lines[index].strip()
        if not stripped or "|" not in stripped:
            break
        cells = _split_table_row(lines[index])
        if len(cells) != column_count:
            raise ValueError(
                "Markdown table rows must have the same column count as the header"
            )
        rows.append([parse_inline(value, base_path) for value in cells])
        index += 1

    return (
        Block(
            kind="table",
            table_rows=rows,
            table_alignments=alignments,
        ),
        index,
    )


def _is_table_start(lines: list[str], index: int) -> bool:
    if index + 1 >= len(lines) or "|" not in lines[index]:
        return False
    separators = _split_table_row(lines[index + 1])
    return bool(separators) and all(
        TABLE_SEPARATOR_RE.fullmatch(value) for value in separators
    )


def _split_table_row(line: str) -> list[str]:
    source = line.strip().removeprefix("|")
    if source.endswith("|") and not source.endswith("\\|"):
        source = source[:-1]

    cells: list[str] = []
    current: list[str] = []
    in_code = False
    index = 0
    while index < len(source):
        character = source[index]
        if not in_code and source.startswith("{{", index):
            end = source.find("}}", index + 2)
            if end >= 0:
                current.append(source[index : end + 2])
                index = end + 2
                continue
        if character == "`":
            in_code = not in_code
            current.append(character)
            index += 1
            continue
        if (
            character == "\\"
            and index + 1 < len(source)
            and source[index + 1] == "|"
        ):
            current.append("|")
            index += 2
            continue
        if character == "|" and not in_code:
            cells.append("".join(current).strip())
            current = []
            index += 1
            continue
        current.append(character)
        index += 1

    cells.append("".join(current).strip())
    return cells


def _table_alignment(separator: str) -> str | None:
    left = separator.startswith(":")
    right = separator.endswith(":")
    if left and right:
        return "center"
    if right:
        return "right"
    if left:
        return "left"
    return None


def _strip_blockquote(line: str) -> str:
    stripped = line.lstrip()
    if stripped.startswith(">"):
        return stripped[1:].lstrip()
    return line.lstrip()


def _join_paragraph_lines(lines: list[str]) -> str:
    # A list item keeps its continuation lines in one paragraph in either mode.
    return next(_paragraph_texts(lines, paragraph_per_line=False), "")


def _paragraph_texts(lines: list[str], *, paragraph_per_line: bool) -> Iterator[str]:
    if not lines:
        return

    # Detect complete code spans before joining: their newlines are not hard breaks.
    source = "\n".join(lines)
    code_ranges = [(match.start(), match.end()) for match in CODE_SPAN_RE.finditer(source)]
    result = lines[0].strip()
    boundary = 0
    for previous, line in zip(lines, lines[1:]):
        boundary += len(previous)
        in_code = any(start <= boundary < end for start, end in code_ranges)
        candidate = line.strip()
        slash_count = len(previous) - len(previous.rstrip("\\"))
        hard_break = not in_code and (previous.endswith("  ") or slash_count % 2 == 1)
        if hard_break:
            if slash_count % 2 == 1:
                result = result[:-1]
            result += "\n" + candidate
        elif paragraph_per_line and not in_code:
            yield result
            result = candidate
        elif candidate:
            if result and _needs_space(result[-1], candidate[0]):
                result += " "
            result += candidate
        boundary += 1
    yield result


def _needs_space(previous_char: str, next_char: str) -> bool:
    return previous_char.isascii() and next_char.isascii() and (
        previous_char.isalnum() or previous_char in {")", "]"}
    ) and (next_char.isalnum() or next_char in {"(", "["})


def _resolve_asset_path(raw_path: str, base_path: Path | None) -> str:
    candidate = raw_path.strip().strip("<>").strip()
    path = Path(candidate)
    if path.is_absolute() or base_path is None:
        return str(path)
    return str((base_path / path).resolve())
