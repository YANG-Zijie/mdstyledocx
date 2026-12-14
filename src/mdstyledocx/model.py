from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Any, Literal


@dataclass
class InlineSpan:
    text: str
    bold: bool = False
    italic: bool = False
    code: bool = False


@dataclass
class ImageSpan:
    path: str
    alt_text: str = ""


@dataclass
class HyperlinkSpan:
    text: str
    target: str


@dataclass
class FigureReferenceSpan:
    figure_id: str


@dataclass
class CitationSpan:
    reference_ids: list[str]
    bold: bool = False
    italic: bool = False


InlineContent = InlineSpan | ImageSpan | HyperlinkSpan | FigureReferenceSpan | CitationSpan
ReviewKind = Literal["insert", "delete", "highlight"]


@dataclass
class ReviewSpan:
    kind: ReviewKind
    children: list[InlineContent]


@dataclass
class CommentSpan:
    text: str


InlineElement = InlineContent | ReviewSpan | CommentSpan


def inline_content(
    spans: list[InlineElement], *, accepted: bool = False
) -> Iterator[InlineContent]:
    """Iterate content for references or the accepted text for titles and numbering."""
    for span in spans:
        if isinstance(span, ReviewSpan):
            if not (accepted and span.kind == "delete"):
                yield from span.children
        elif not isinstance(span, CommentSpan):
            yield span


TableCell = list[InlineElement]
TableRow = list[TableCell]


@dataclass
class Block:
    kind: str
    spans: list[InlineElement] = field(default_factory=list)
    level: int = 0
    blank_lines: int = 1
    list_kind: str | None = None
    list_level: int = 0
    number: int | None = None
    table_rows: list[TableRow] = field(default_factory=list)
    table_alignments: list[str | None] = field(default_factory=list)
    alignment: str | None = None


@dataclass
class FigureBlock:
    figure_id: str | None
    image: ImageSpan
    title: str | None = None
    legend: str | None = None
    kind: str = field(default="figure", init=False)


@dataclass
class ReferenceEntry:
    reference_id: str
    entry_type: str
    fields: dict[str, str]


@dataclass
class ReferencesBlock:
    entries: list[ReferenceEntry]
    kind: str = field(default="references", init=False)


DocumentBlock = Block | FigureBlock | ReferencesBlock


@dataclass
class Document:
    metadata: dict[str, Any] = field(default_factory=dict)
    blocks: list[DocumentBlock] = field(default_factory=list)
